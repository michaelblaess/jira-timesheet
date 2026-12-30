"""Ablaeufe rund um den geladenen Monat, gefunden im Review vom 30.12.2026.

Monatswechsel waehrend eines Abrufs, gescheiterte Abrufe, geaenderte
Einstellungen und der Screenshot-Modus ueber mehrere Reiter hinweg.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import httpx
import pytest
from textual.widgets import Input, TabbedContent
from textual_widgets import DISCLAIMER_VERSION

from ticketprofiler_tui.app import TicketProfilerApp
from ticketprofiler_tui.i18n import load_locale
from ticketprofiler_tui.models.settings import Settings
from ticketprofiler_tui.models.timesheet import WorklogEntry
from ticketprofiler_tui.screens.settings_screen import SettingsScreen
from ticketprofiler_tui.services import cache_service
from ticketprofiler_tui.services.cache_service import CacheService
from ticketprofiler_tui.services.duration import parse_number
from ticketprofiler_tui.services.jira_client import JiraClientError
from ticketprofiler_tui.services.manual_entry_service import ManualEntry
from ticketprofiler_tui.services.ticket_board import Board, Group, Role, Statistics, Ticket
from ticketprofiler_tui.widgets.config_panel import ConfigPanel
from ticketprofiler_tui.widgets.summary_panel import SummaryPanel
from ticketprofiler_tui.widgets.ticket_board_table import TicketBoardTable
from ticketprofiler_tui.widgets.timesheet_table import TimesheetTable

HOST = "https://geheim.example.com"
MAIL = "ich@example.com"
FEB, JAN = date(2025, 2, 1), date(2025, 1, 1)


class FakeClient:
    """Jira-Attrappe, deren Abrufe sich anhalten und zum Scheitern bringen lassen."""

    calls: list[date] = []
    gate: asyncio.Event | None = None
    error: Exception | None = None

    def __init__(self, **_: Any) -> None:
        pass

    async def get_worklogs(self, date_from: date, date_to: date) -> list[WorklogEntry]:
        FakeClient.calls.append(date_from)
        if FakeClient.gate is not None:
            await FakeClient.gate.wait()
        if FakeClient.error is not None:
            raise FakeClient.error
        day = date_from.replace(day=3)
        return [WorklogEntry(day, f"GEHEIM-{date_from.month}", "Echter Titel", "Ich", "", 8.0)]

    async def is_issue_visible(self, key: str) -> bool:
        return not key.startswith("ARCHIV")

    async def get_ticket_lifecycle(self, key: str) -> Any:
        raise httpx.ConnectError("kein Netz")


def board() -> Board:
    tickets = [Ticket(key=f"GEHEIM-{i}", summary="Echt", status="Intern", url=f"{HOST}/{i}") for i in (1, 2)]
    return Board(groups=[Group(role=Role.ACTIVE, tickets=tickets)], tickets=tickets, unknown_status=["Intern"])


@pytest.fixture
def app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TicketProfilerApp:
    load_locale("de")
    monkeypatch.setattr(Settings, "SETTINGS_DIR", tmp_path)
    monkeypatch.setattr(Settings, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(cache_service, "CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr("ticketprofiler_tui.app.JiraClient", FakeClient)
    monkeypatch.setattr("ticketprofiler_tui.services.jira_client.JiraClient", FakeClient)
    FakeClient.calls, FakeClient.gate, FakeClient.error = [], None, None

    async def fake_board(*_: Any, **__: Any) -> Board:
        return board()

    monkeypatch.setattr("ticketprofiler_tui.app.load_board", fake_board)
    Settings(
        jira_host=HOST,
        jira_token="t",
        email=MAIL,
        hourly_rate=100.0,
        last_date_from="2025-02-01",
        last_date_to="2025-02-28",
        team_members=[{"display_name": "Kollegin, Echte", "account_ids": ["a1"]}],
    ).save()
    instance = TicketProfilerApp()
    instance._disclaimer.record()
    assert instance._disclaimer.accepted_version == DISCLAIMER_VERSION
    return instance


async def until(pilot: Any, condition: Callable[[], bool], what: str) -> None:
    deadline = time.monotonic() + 10.0
    while not condition():
        assert time.monotonic() < deadline, what
        await pilot.pause(0.01)


async def settle(pilot: Any) -> None:
    for _ in range(15):
        await pilot.pause()


async def loaded(app: TicketProfilerApp, pilot: Any) -> None:
    await until(pilot, lambda: app._timesheet is not None and not app._generating, "Monat geladen")
    await settle(pilot)


async def open_tab(app: TicketProfilerApp, pilot: Any, name: str) -> None:
    app.query_one("#view-tabs", TabbedContent).active = name
    await settle(pilot)
    assert app._active_tab() == name


def summary(app: TicketProfilerApp) -> str:
    return " ".join(f"{i.label} {i.value}" for i in app.query_one("#summary-panel", SummaryPanel)._items)


# --- Monatswechsel ----------------------------------------------------------


async def test_browsing_during_a_fetch_keeps_the_other_cache(app: TicketProfilerApp) -> None:
    january = [
        WorklogEntry(date(2025, 1, 7), "OFFEN-1", "", "Ich", "", 5.0),
        WorklogEntry(date(2025, 1, 8), "ARCHIV-1", "", "Ich", "", 3.0),
    ]
    CacheService.save(2025, 1, MAIL, january)
    FakeClient.gate = asyncio.Event()
    async with app.run_test(size=(140, 45)) as pilot:
        await until(pilot, lambda: FakeClient.calls == [FEB], "Februar wird geholt")
        app.action_prev_month()
        FakeClient.gate.set()
        await loaded(app, pilot)
        await until(pilot, lambda: app._timesheet is not None and app._timesheet.date_from == JAN, "Januar")
    assert {e.ticket for e in CacheService.load(2025, 1, MAIL)} == {"OFFEN-1", "ARCHIV-1"}


async def test_failed_month_change_leaves_nothing_to_export(app: TicketProfilerApp) -> None:
    async with app.run_test(size=(140, 45)) as pilot:
        await loaded(app, pilot)
        FakeClient.error = JiraClientError("weg")
        app.action_prev_month()
        await until(pilot, lambda: len(FakeClient.calls) == 2 and not app._generating, "Januar scheitert")
        assert app._timesheet is None
        assert app.check_action("export", ()) is None


async def test_failed_refresh_keeps_the_same_month(app: TicketProfilerApp) -> None:
    async with app.run_test(size=(140, 45)) as pilot:
        await loaded(app, pilot)
        FakeClient.error = JiraClientError("weg")
        app.action_refresh()
        await until(pilot, lambda: len(FakeClient.calls) == 2 and not app._generating, "F5 scheitert")
        assert app._timesheet is not None
        assert app.query_one("#timesheet-table", TimesheetTable)._row_entries


async def test_manual_entry_needs_no_network(app: TicketProfilerApp, monkeypatch: pytest.MonkeyPatch) -> None:
    # Wie der laufende Monat: nie im Cache.
    monkeypatch.setattr(CacheService, "is_cacheable", staticmethod(lambda year, month: False))
    async with app.run_test(size=(140, 45)) as pilot:
        await loaded(app, pilot)
        app._manual_entries.add(ManualEntry(date(2025, 2, 4), summary="Meine Zeit", hours=1.0))
        FakeClient.error = JiraClientError("offline")
        app._reload_after_manual_change()
        await settle(pilot)
        await loaded(app, pilot)
        assert app._timesheet is not None and app._timesheet.total_hours == 9.0
        assert len(FakeClient.calls) == 1


async def test_nothing_is_fetched_before_the_disclaimer(app: TicketProfilerApp) -> None:
    (Settings.SETTINGS_DIR / "disclaimer.json").unlink()
    async with app.run_test(size=(140, 45)) as pilot:
        await settle(pilot)
        assert FakeClient.calls == []
        app.pop_screen()
        app._on_disclaimer(True)
        await until(pilot, lambda: FakeClient.calls == [FEB], "erst nach Zustimmung")


async def test_zero_jumps_to_the_current_month(app: TicketProfilerApp) -> None:
    async with app.run_test(size=(140, 45)) as pilot:
        await loaded(app, pilot)
        await pilot.press("0")
        assert app.query_one("#config-panel", ConfigPanel).date_from == date.today().replace(day=1)


# --- Screenshot-Modus -------------------------------------------------------


async def test_censorship_survives_month_change_and_refresh(app: TicketProfilerApp) -> None:
    async with app.run_test(size=(140, 45)) as pilot:
        await loaded(app, pilot)
        await open_tab(app, pilot, "tab-team")
        app.action_toggle_anon()
        app.action_prev_month()
        await until(pilot, lambda: JAN in FakeClient.calls and not app._generating, "Januar")
        app.action_refresh()
        await settle(pilot)
        await loaded(app, pilot)
        assert app._anonymized
        assert app.sub_title != ""
        assert "Echte" not in summary(app)
        await open_tab(app, pilot, "tab-list")
        assert "•" in summary(app) and "800" not in summary(app)
        screen = app.export_screenshot()
        for secret in ("Kollegin", "GEHEIM", "geheim.example", "Echter", "Intern"):
            assert secret not in screen, secret


async def test_no_action_on_an_invisible_row(app: TicketProfilerApp) -> None:
    app._manual_entries.add(ManualEntry(date(2025, 2, 1), summary="Meine Zeit", hours=1.0))
    async with app.run_test(size=(140, 45)) as pilot:
        await loaded(app, pilot)
        await open_tab(app, pilot, "tab-new")
        for action in ("delete_manual", "show_details", "manual_entry"):
            assert not app.check_action(action, ())


# --- Einstellungen ----------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "value"),
    [("85,50", 85.5), ("85.50", 85.5), ("1.650,5", 1650.5), ("", None), ("abc", None), ("inf", None), ("-3", None)],
)
def test_numbers_german_and_english(text: str, value: float | None) -> None:
    assert parse_number(text) == value


async def test_settings_dialog(app: TicketProfilerApp) -> None:
    async with app.run_test(size=(140, 45)) as pilot:
        await loaded(app, pilot)
        app.action_show_settings()
        await settle(pilot)
        dialog = app.screen
        assert isinstance(dialog, SettingsScreen)
        rate = dialog.query_one("#set-hourly-rate", Input)

        rate.value = "85,5O"
        dialog.action_save()
        await settle(pilot)
        assert app.screen is dialog, "ungueltige Zahl darf den Dialog nicht schliessen"

        # Waehrend der Dialog offen ist, merkt sich ein Abruf den neuen Zeitraum.
        app._settings.last_date_from = "2025-01-01"
        rate.value = "85,50"
        dialog.query_one("#set-hours-per-day", Input).value = "6"
        dialog.action_save()
        await settle(pilot)
        await loaded(app, pilot)
        assert app._settings.hourly_rate == 85.5
        assert app._settings.last_date_from != "" and app._settings.hours_per_day == 6.0
        assert "684,00" in summary(app)
        assert app.query_one("#timesheet-table", TimesheetTable)._hours_per_day == 6.0


# --- Ticketlisten -----------------------------------------------------------


async def test_a_click_opens_a_ticket_once(app: TicketProfilerApp, monkeypatch: pytest.MonkeyPatch) -> None:
    opened: list[str] = []
    monkeypatch.setattr("ticketprofiler_tui.app.webbrowser.open", opened.append)
    async with app.run_test(size=(140, 45)) as pilot:
        await loaded(app, pilot)
        await open_tab(app, pilot, "tab-assigned")
        await pilot.press("down")
        assert app.query_one("#board-assigned", TicketBoardTable).current_ticket() is not None
        await pilot.click("#board-data-assigned", offset=(4, 2))
        await settle(pilot)
        assert opened == [f"{HOST}/1"]
        await pilot.press("enter")
        await settle(pilot)
        assert opened == [f"{HOST}/1"] * 2


async def test_collapsed_groups_leave_no_stale_rows(app: TicketProfilerApp) -> None:
    async with app.run_test(size=(140, 45)) as pilot:
        await loaded(app, pilot)
        await open_tab(app, pilot, "tab-assigned")
        widget = app.query_one("#board-assigned", TicketBoardTable)
        widget._row_groups["99"] = Role.BACKLOG
        widget._refresh()
        assert set(widget._row_groups.values()) == {Role.ACTIVE}


async def test_statistics_are_fetched_again_after_refresh(
    app: TicketProfilerApp, monkeypatch: pytest.MonkeyPatch
) -> None:
    fetched: list[int] = []

    async def fake_statistics(*_: Any, **__: Any) -> Statistics:
        fetched.append(1)
        return Statistics()

    monkeypatch.setattr("ticketprofiler_tui.app.load_statistics", fake_statistics)
    async with app.run_test(size=(140, 45)) as pilot:
        await loaded(app, pilot)
        await open_tab(app, pilot, "tab-assigned")
        app.query_one("#board-stats Collapsible").collapsed = False
        await until(pilot, lambda: len(fetched) == 1, "erster Abruf")
        app.action_refresh()
        await until(pilot, lambda: len(fetched) == 2, "F5 holt sie neu")


async def test_analysis_without_network_is_a_message(app: TicketProfilerApp) -> None:
    async with app.run_test(size=(140, 45)) as pilot:
        await loaded(app, pilot)
        app._fetch_ticket_report("GEHEIM-1")
        await settle(pilot)
        assert len(app.screen_stack) == 1


# --- Platz ------------------------------------------------------------------


@pytest.mark.parametrize("size", [(80, 24), (100, 30), (140, 45)])
@pytest.mark.parametrize("tab", ["tab-list", "tab-relevant", "tab-team", "tab-new"])
async def test_everything_important_is_on_screen(app: TicketProfilerApp, size: tuple[int, int], tab: str) -> None:
    async with app.run_test(size=size) as pilot:
        await loaded(app, pilot)
        await open_tab(app, pilot, tab)
        assert app.screen.scroll_offset.y == 0
        ids = ["#config-panel", "#view-tabs", "#summary-panel"]
        ids += {"tab-relevant": ["#board-search-relevant"], "tab-team": ["#board-search-team"]}.get(tab, [])
        for name in ids:
            region = app.query_one(name).region
            assert region.area > 0, name
            assert region.right <= size[0] and region.bottom <= size[1], (name, region)
