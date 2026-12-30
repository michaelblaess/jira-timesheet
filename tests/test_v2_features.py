"""Neue Funktionen in 2.0: Zugaenge, Schluesselspeicher, Luecken, Serien, englischer Export."""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from rich.text import Text
from textual.widgets import Input, Static

from tests.test_month_flow import FakeClient, app, loaded, open_tab, settle, until  # noqa: F401
from ticketprofiler_tui.app import TicketProfilerApp
from ticketprofiler_tui.i18n import current_language, load_locale, t, use_language
from ticketprofiler_tui.models.export_format import EXCEL, suggested_name
from ticketprofiler_tui.models.profiles import active_name, add_profile, profile_names, remove_profile, switch_profile
from ticketprofiler_tui.models.secret_store import SecretStore, system_backend
from ticketprofiler_tui.models.settings import Settings
from ticketprofiler_tui.models.timesheet import WorklogEntry
from ticketprofiler_tui.screens.confirm_screen import ConfirmScreen
from ticketprofiler_tui.screens.manual_entry_screen import ManualEntryScreen
from ticketprofiler_tui.screens.profiles_screen import ProfileAction, ProfileChoice, ProfilesScreen
from ticketprofiler_tui.services.cache_service import CacheService
from ticketprofiler_tui.services.holiday_service import HolidayService
from ticketprofiler_tui.services.manual_entry_service import ManualEntry, ManualEntryService
from ticketprofiler_tui.services.markdown_exporter import MarkdownExporter
from ticketprofiler_tui.services.ticket_report import build_report
from ticketprofiler_tui.services.ticket_report.render import build_html
from ticketprofiler_tui.services.timesheet_service import TimesheetService
from ticketprofiler_tui.widgets.timesheet_table import TimesheetTable

FIRST, LAST = date(2025, 2, 1), date(2025, 2, 28)


class FakeVault:
    """Schluesselspeicher im Arbeitsspeicher, der sich sperren laesst."""

    def __init__(self) -> None:
        self.values: dict[str, str] = {}
        self.locked = False
        self.writes = 0

    def _check(self) -> None:
        if self.locked:
            raise RuntimeError("gesperrt")

    def get_password(self, service: str, username: str) -> str | None:
        self._check()
        return self.values.get(username)

    def set_password(self, service: str, username: str, password: str) -> None:
        self._check()
        self.writes += 1
        self.values[username] = password

    def delete_password(self, service: str, username: str) -> None:
        self._check()
        del self.values[username]


@pytest.fixture
def vault(monkeypatch: pytest.MonkeyPatch) -> FakeVault:
    fake = FakeVault()
    monkeypatch.setattr(Settings, "_store", SecretStore(fake))
    monkeypatch.setattr(Settings, "_unreadable", set())
    return fake


def stored() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(Settings.SETTINGS_FILE.read_text(encoding="utf-8"))
    return data


def reopened(vault: FakeVault, monkeypatch: pytest.MonkeyPatch) -> Settings:
    """Wie ein neuer Programmstart: nichts mehr im Arbeitsspeicher."""
    monkeypatch.setattr(Settings, "_store", SecretStore(vault))
    return Settings.load()


# --- Schluesselspeicher -----------------------------------------------------


def test_tests_never_reach_the_real_vault() -> None:
    assert system_backend() is None


def test_token_moves_out_of_the_file(vault: FakeVault, monkeypatch: pytest.MonkeyPatch) -> None:
    Settings.SETTINGS_FILE.write_text(json.dumps({"jira_token": "GEHEIM", "email": "a"}), encoding="utf-8")
    Settings.load().save()
    assert "GEHEIM" not in Settings.SETTINGS_FILE.read_text(encoding="utf-8")
    assert reopened(vault, monkeypatch).jira_token == "GEHEIM"


def test_vault_is_only_written_on_change(vault: FakeVault) -> None:
    settings = Settings(jira_token="T")
    for _ in range(3):
        settings.save()
    assert vault.writes == 1


def test_without_a_vault_the_file_keeps_the_token() -> None:
    Settings(jira_token="T").save()
    assert stored()["jira_token"] == "T"


def test_failed_write_keeps_the_token_in_the_file(vault: FakeVault) -> None:
    vault.locked = True
    Settings(jira_token="T").save()
    assert stored()["jira_token"] == "T"


def test_a_locked_vault_does_not_lose_the_token(vault: FakeVault, monkeypatch: pytest.MonkeyPatch) -> None:
    Settings(jira_token="T").save()
    vault.locked = True
    settings = reopened(vault, monkeypatch)
    assert settings.jira_token == ""
    settings.theme = "anders"
    settings.save()
    vault.locked = False
    settings.save()
    assert reopened(vault, monkeypatch).jira_token == "T"


def test_switching_the_vault_off_brings_the_token_back(vault: FakeVault) -> None:
    settings = Settings(jira_token="T")
    settings.save()
    settings.use_keyring = False
    settings.save()
    assert stored()["jira_token"] == "T"
    assert vault.values == {}


def test_the_log_never_shows_a_secret(
    vault: FakeVault, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def refuse(service: str, username: str, password: str) -> None:
        raise RuntimeError(f"abgelehnt: {password}")

    monkeypatch.setattr(vault, "set_password", refuse)
    Settings(jira_token="GEHEIM").save()
    assert "RuntimeError" in caplog.text
    assert "GEHEIM" not in caplog.text


# --- Zugaenge ---------------------------------------------------------------


def test_switching_there_and_back_changes_nothing(vault: FakeVault, monkeypatch: pytest.MonkeyPatch) -> None:
    settings = Settings(
        jira_host="https://a.example", jira_token="A", email="ich", hourly_rate=90.0, ca_bundle="ca.pem"
    )
    before = settings.to_dict()
    new = add_profile(settings, "Kunde B")
    assert switch_profile(settings, new)
    assert (settings.jira_host, settings.jira_token, settings.hourly_rate, settings.ca_bundle) == (
        "",
        "",
        0.0,
        "ca.pem",
    )
    settings.jira_host, settings.jira_token = "https://b.example", "B"
    settings.save()

    settings = reopened(vault, monkeypatch)
    assert (settings.jira_token, active_name(settings)) == ("B", "Kunde B")
    assert switch_profile(settings, "")
    after = settings.to_dict()
    assert settings.jira_token == "A"
    ignored = {"profiles", "profile_name"}
    assert {k: v for k, v in after.items() if k not in ignored} == {k: v for k, v in before.items() if k not in ignored}
    assert [name for _, name in profile_names(settings)] == ["a.example", "Kunde B"]


def test_the_first_account_keeps_its_cache_and_the_second_gets_its_own() -> None:
    settings = Settings(email="ich@example.com")
    assert settings.cache_key == "ich@example.com"
    CacheService.save(2025, 1, settings.cache_key, [WorklogEntry(date(2025, 1, 7), "A-1", "", "", "", 1.0)])
    switch_profile(settings, add_profile(settings, "B"))
    settings.email = "ich@example.com"
    assert not CacheService.has_cache(2025, 1, settings.cache_key)


def test_the_active_account_cannot_be_removed() -> None:
    settings = Settings()
    other = add_profile(settings, "B")
    assert not remove_profile(settings, "")
    assert remove_profile(settings, other)


def test_manual_entries_belong_to_one_account(tmp_path: Path) -> None:
    with ManualEntryService(tmp_path / "m.db") as service:
        service.add(ManualEntry(FIRST, summary="A", hours=1.0))
        service.profile = "b"
        assert service.entries_between(FIRST, LAST) == []


async def test_switching_in_the_app(app: TicketProfilerApp) -> None:  # noqa: F811
    async with app.run_test(size=(140, 45)) as pilot:
        await loaded(app, pilot)
        app.action_profiles()
        await settle(pilot)
        assert isinstance(app.screen, ProfilesScreen)
        app.screen.query_one("#profiles-name", Input).value = "Kunde B"
        await pilot.click("#profiles-add")
        await settle(pilot)
        app.pop_screen()
        assert app._timesheet is None
        assert "Kunde B" in app.query_one("#config-panel")._title  # type: ignore[attr-defined]
        assert len(FakeClient.calls) == 1, "ohne Zugang kein Abruf"
        app._on_profile_chosen(ProfileChoice(ProfileAction.SWITCH, ""))
        await loaded(app, pilot)
        assert app._timesheet is not None


# --- Luecken und Serien -----------------------------------------------------


async def test_next_gap_then_enter_records_there(app: TicketProfilerApp) -> None:  # noqa: F811
    async with app.run_test(size=(140, 45)) as pilot:
        await loaded(app, pilot)
        table = app.query_one("#timesheet-table", TimesheetTable)
        await pilot.press("n")
        assert table.current_date() == date(2025, 2, 4)
        await pilot.press("n")
        assert table.current_date() == date(2025, 2, 5)
        await pilot.press("enter")
        await settle(pilot)
        dialog = app.screen
        assert isinstance(dialog, ManualEntryScreen)
        assert dialog.query_one("#manual-date", Input).value == "05.02.2025"
        dialog.query_one("#manual-until", Input).value = "10.02.2025"
        dialog.query_one("#manual-summary", Input).value = "Schulung"
        dialog.query_one("#manual-hours", Input).value = "8"
        dialog.action_save()
        await settle(pilot)
        await loaded(app, pilot)
        days = [e.entry_date.day for e in app._manual_entries.entries_between(FIRST, LAST)]
        assert days == [5, 6, 7, 10], "Wochenende bleibt frei"
        assert table.current_date() == date(2025, 2, 5), "der Cursor bleibt, wo erfasst wurde"
        await pilot.press("n")
        assert table.current_date() == date(2025, 2, 11)


async def test_duplicate_goes_to_the_next_working_day(app: TicketProfilerApp) -> None:  # noqa: F811
    app._manual_entries.add(ManualEntry(date(2025, 2, 7), summary="Freitag", hours=2.0))
    async with app.run_test(size=(140, 45)) as pilot:
        await loaded(app, pilot)
        entry = next(e for e in app._timesheet.all_entries if e.manual)  # type: ignore[union-attr]
        app._duplicate_manual(entry)
        await settle(pilot)
        dialog = app.screen
        assert isinstance(dialog, ManualEntryScreen)
        assert dialog.query_one("#manual-date", Input).value == "10.02.2025"
        dialog.action_save()
        await settle(pilot)
        assert [e.entry_date.day for e in app._manual_entries.entries_between(FIRST, LAST)] == [7, 10]


async def test_range_must_make_sense(app: TicketProfilerApp) -> None:  # noqa: F811
    async with app.run_test(size=(80, 24)) as pilot:
        await loaded(app, pilot)
        app._open_manual_dialog(existing=None, default_date=date(2025, 2, 5))
        await settle(pilot)
        dialog = app.screen
        for until_text in ("01.02.2025", "05.02.2030", "morgen"):
            dialog.query_one("#manual-until", Input).value = until_text
            dialog.action_save()  # type: ignore[attr-defined]
            await settle(pilot)
            assert app.screen is dialog
        error = dialog.query_one("#manual-error").region
        assert error.height > 0 and error.bottom < dialog.query_one("#manual-buttons").region.y + 1


def test_all_or_nothing(tmp_path: Path) -> None:
    with ManualEntryService(tmp_path / "m.db") as service:
        good = ManualEntry(FIRST, summary="A", hours=1.0)
        bad = ManualEntry(FIRST, summary=None, hours=1.0)  # type: ignore[arg-type]
        assert service.add_many([good, bad]) == []
        assert service.count() == 0


# --- Englisch ---------------------------------------------------------------


def test_export_in_english_while_the_interface_stays_german() -> None:
    load_locale("de")
    sheet = TimesheetService.build_timesheet(
        [WorklogEntry(date(2025, 2, 3), "A-1", "Titel", "Me", "", 8.0)], "Me", "m", FIRST, LAST
    )
    with use_language("en"):
        text = MarkdownExporter().render(sheet, HolidayService("SN").get_missing_workdays(FIRST, LAST, set()), 8.0)
        name = suggested_name(EXCEL, FIRST, LAST)
    assert "# Timesheet" in text and "| Mon |" in text and "Description" in text
    assert name.startswith("Timesheet_")
    assert current_language() == "de"
    assert "# Stundenzettel" in MarkdownExporter().render(sheet, [], 8.0)


def test_holidays_have_english_names() -> None:
    with use_language("en"):
        assert HolidayService("SN").get_holiday_name(date(2025, 12, 25)) == "Christmas Day"
    assert HolidayService("SN").get_holiday_name(date(2025, 12, 25)) == "Erster Weihnachtstag"


GERMAN = ("Ticket angelegt", "Kommentar", "Änderung", "Arbeitszeit", "Liegezeit", "Beteiligte", "Zuweisung", "Verknüpf")


def test_report_in_english_means_the_same() -> None:
    def change(stamp: str, field: str, old: str | None, new: str | None) -> dict[str, Any]:
        item = {"field": field, "fromString": old, "toString": new}
        return {"created": f"2025-02-{stamp}.000+0100", "author": {"displayName": "Two, Ann"}, "items": [item]}

    issue = {
        "key": "A-1",
        "fields": {
            "summary": "Title",
            "created": "2025-02-03T08:00:00.000+0100",
            "reporter": {"displayName": "One, Bob"},
            "assignee": {"displayName": "Two, Ann"},
            "status": {"name": "Done"},
        },
    }
    changelog = [
        change("04T09:00:00", "assignee", None, "Two, Ann"),
        change("05T09:00:00", "status", "To Do", "In Progress"),
        change("06T09:00:00", "description", "a", "b"),
        change("07T09:00:00", "Link", "blocks B-2", None),
        change("07T10:00:00", "Attachment", None, "a.png"),
        change("07T10:00:20", "Attachment", None, "b.png"),
        change("14T09:00:00", "status", "In Progress", "Done"),
    ]
    comments = [{"created": "2025-02-14T10:00:00.000+0100", "author": {"displayName": "One, Bob"}, "body": "Really?"}]
    german = build_report(issue, changelog, comments, "https://x/browse")
    with use_language("en"):
        english = build_report(issue, changelog, comments, "https://x/browse")
        html = build_html(english)
    assert [f.tone for f in german.findings] == [f.tone for f in english.findings]
    assert [m.tone for m in german.metrics] == [m.tone for m in english.metrics]
    assert [s.attachments for s in english.segments] == [0, 2, 0]
    scope = next(m for m in english.metrics if m.label == "Scope changes")
    assert scope.value == "1"
    assert '<html lang="en">' in html
    visible = re.sub(r"<style>.*?</style>", "", html, flags=re.S)
    assert [word for word in GERMAN if word in visible] == []
    assert "report." not in html


@pytest.mark.parametrize("name", ["[Kunde] A", "[/b]", "[@click=app.quit]weg[/]"])
async def test_confirm_dialog_shows_names_literally(app: TicketProfilerApp, name: str) -> None:  # noqa: F811
    """Ein Name mit eckigen Klammern ist Text, kein Markup - er liess den Dialog sonst abstuerzen."""
    async with app.run_test(size=(140, 45)) as pilot:
        await app.push_screen(ConfirmScreen(name, title=name))
        await pilot.pause()
        for widget in app.screen.query(Static):
            if widget.id in ("confirm-title", "confirm-message"):
                assert str(widget.render()) == name


async def test_foreign_text_in_hints_and_log_stays_literal(app: TicketProfilerApp) -> None:  # noqa: F811
    """Fehlertext vom Server und Anzeigenamen aus Jira duerfen kein Markup sein."""
    foreign = "[@click=app.quit]weg[/] [/b]"
    async with app.run_test(size=(140, 45)) as pilot:
        await loaded(app, pilot)
        app._new_failed(foreign)
        app._board_failed(app._board_widget("team"), foreign)
        await pilot.pause()
        for widget_id in ("#new-hint", "#board-hint-team"):
            assert str(app.query_one(widget_id, Static).render()) == foreign
        # Zweimal gemeldet, zweimal im Log - eine Zeile mit kaputtem Markup ging bisher verloren.
        assert Text.from_markup(app._render_log_line(app._log_lines[-1])).plain == foreign


def test_tls_message_carries_no_markup() -> None:
    """Die Meldung steht auch in der Einblendung, und die zeigt Auszeichnung woertlich."""
    for lang in ("de", "en"):
        with use_language(lang):
            assert "[" not in t("jira.tls_failed", error="x")
