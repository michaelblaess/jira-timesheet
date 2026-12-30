"""Titel aus Jira sind Fremdtext und stehen woertlich da."""

from __future__ import annotations

import sys
from datetime import date

import pytest
from textual.app import App
from textual.widgets import DataTable, Static
from textual_widgets import ClickableLinksMixin

from tests.test_new_tickets import _tickets
from ticketprofiler_tui.app import TicketProfilerApp
from ticketprofiler_tui.models.settings import Settings
from ticketprofiler_tui.models.timesheet import WorklogEntry
from ticketprofiler_tui.screens.detail_screen import DetailScreen
from ticketprofiler_tui.widgets.new_tickets_panel import NewTicketsPanel

BOESE = "[Webshop] Warenkorb [/x] [@click=app.quit]KLICK[/]"


class _HostApp(ClickableLinksMixin, App[None]):
    pass


async def test_detailansicht_zeigt_titel_woertlich() -> None:
    entry = WorklogEntry(date=date(2026, 12, 29), ticket="PROJ-1", summary=BOESE, author=BOESE, budget="", hours=1.0)
    app = _HostApp()
    async with app.run_test(size=(140, 40)) as pilot:
        await app.push_screen(DetailScreen(entry, "https://jira.example.com"))
        await pilot.pause()
        assert BOESE in str(app.screen.query_one("#detail-title", Static).render())
        assert any(BOESE in str(zeile.render()) for zeile in app.screen.query(".detail-row").results(Static))
        assert "https://jira.example.com/browse/PROJ-1" in str(app.screen.query_one("#detail-link", Static).render())


async def test_neue_tickets_zeigen_titel_woertlich() -> None:
    class Host(App[None]):
        def compose(self):  # type: ignore[no-untyped-def]
            yield NewTicketsPanel(id="neu")

    app = Host()
    async with app.run_test(size=(160, 40)) as pilot:
        panel = app.query_one(NewTicketsPanel)
        ticket = _tickets()[0]
        object.__setattr__(ticket, "summary", BOESE)
        panel.displayed = lambda: [ticket]  # type: ignore[method-assign]
        panel._tickets = [ticket]
        panel._refresh()
        await pilot.pause()
        zelle = app.query_one("#new-data", DataTable).get_row_at(0)[1]
        assert getattr(zelle, "plain", None) == BOESE


@pytest.mark.skipif(sys.platform == "win32", reason="Dateirechte gibt es so nur unter Linux und macOS")
def test_einstellungen_sind_nur_fuer_den_benutzer_lesbar() -> None:
    Settings().save()
    assert Settings.SETTINGS_DIR.stat().st_mode & 0o077 == 0


def test_meldungen_sind_nie_markup(monkeypatch: pytest.MonkeyPatch) -> None:
    """Widgets reichen ``markup=True`` von sich aus durch, auch das muss ins Leere laufen."""
    gesehen: list[object] = []
    monkeypatch.setattr(App, "notify", lambda self, message, *, markup=True, **rest: gesehen.append(markup))
    TicketProfilerApp.notify(TicketProfilerApp.__new__(TicketProfilerApp), "Titel [/x]")
    TicketProfilerApp.notify(TicketProfilerApp.__new__(TicketProfilerApp), "Titel [/x]", markup=True)
    assert gesehen == [False, False]
