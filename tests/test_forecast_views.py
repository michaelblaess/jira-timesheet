"""Planungsmodus in Stundenzettel und Jahresansicht."""

from __future__ import annotations

from datetime import date

import pytest
from textual.app import App, ComposeResult
from textual.widgets import DataTable

from ticketprofiler_tui.i18n import load_locale, t
from ticketprofiler_tui.models.timesheet import Timesheet, TimesheetDay, WorklogEntry
from ticketprofiler_tui.widgets.calendar_view import FORECAST_ARROW
from ticketprofiler_tui.widgets.summary_panel import forecast_items
from ticketprofiler_tui.widgets.timesheet_table import TimesheetTable
from ticketprofiler_tui.widgets.year_panel import MonthTile, YearPanel

HEUTE = date(2026, 12, 7)


@pytest.fixture(autouse=True)
def _deutsch() -> None:
    load_locale("de")


def _dezember() -> Timesheet:
    eintrag = WorklogEntry(date=HEUTE, ticket="PROJ-1", summary="Termin", author="x", budget="", hours=0.75)
    return Timesheet(
        developer="x",
        email="",
        date_from=date(2026, 12, 1),
        date_to=date(2026, 12, 31),
        days=[TimesheetDay(date=HEUTE, entries=[eintrag])],
    )


class _Tabelle(App[None]):
    def compose(self) -> ComposeResult:
        yield TimesheetTable(id="timesheet-table")


def _zeilen(app: _Tabelle) -> list[str]:
    table = app.query_one("#timesheet-data", DataTable)
    return [" | ".join(str(c) for c in table.get_row_at(i)) for i in range(table.row_count)]


class TestStundenzettel:
    async def test_planzeile_unter_der_buchung_und_eigener_plantag(self) -> None:
        app = _Tabelle()
        async with app.run_test(size=(160, 40)) as pilot:
            widget = app.query_one(TimesheetTable)
            # 8.12. ist als Luecke gemeldet - die Planung ersetzt sie.
            luecke = t("gap.no_entry")
            widget.load_timesheet(_dezember(), missing_days=[(date(2026, 12, 8), luecke)])
            widget.set_forecast({HEUTE: 8.0, date(2026, 12, 8): 8.0})
            await pilot.pause()
            zeilen = _zeilen(app)
        assert len(zeilen) == 3
        assert "PROJ-1" in zeilen[0]
        # Planzeile des 7.: Tagesplan 8,00, Tagessumme gebucht plus Rest = 8,00.
        assert "Plan" in zeilen[1] and f"{FORECAST_ARROW}8,00" in zeilen[1]
        assert "08.12." in zeilen[2] and "Plan" in zeilen[2]
        assert luecke not in " ".join(zeilen)

    async def test_planzeile_hat_keinen_eintrag(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Details, Loeschen und Export sehen die Planzeile nicht."""
        # Das verzoegerte Springen auf "heute" darf den Cursor nicht zurueckholen -
        # HEUTE kann das echte Datum sein, auf langsamen Runnern kommt der Sprung spaet.
        monkeypatch.setattr(TimesheetTable, "_focus_today", lambda self: None)
        app = _Tabelle()
        async with app.run_test(size=(160, 40)) as pilot:
            widget = app.query_one(TimesheetTable)
            widget.load_timesheet(_dezember(), missing_days=[])
            widget.set_forecast({date(2026, 12, 8): 8.0})
            await pilot.pause()
            app.query_one("#timesheet-data", DataTable).move_cursor(row=1)
            await pilot.pause()
            assert widget.current_entry() is None
            assert widget.current_date() == date(2026, 12, 8)

    async def test_filter_blendet_planzeilen_aus(self) -> None:
        app = _Tabelle()
        async with app.run_test(size=(160, 40)) as pilot:
            widget = app.query_one(TimesheetTable)
            widget.load_timesheet(_dezember(), missing_days=[])
            widget.set_forecast({HEUTE: 8.0, date(2026, 12, 8): 8.0})
            widget._filter_text = "PROJ"
            widget._refresh()
            await pilot.pause()
            zeilen = _zeilen(app)
        assert len(zeilen) == 1
        assert "Plan" not in zeilen[0]

    async def test_ohne_planung_wie_bisher(self) -> None:
        app = _Tabelle()
        async with app.run_test(size=(160, 40)) as pilot:
            widget = app.query_one(TimesheetTable)
            widget.load_timesheet(_dezember(), missing_days=[])
            widget.set_forecast({})
            await pilot.pause()
            assert len(_zeilen(app)) == 1


class TestJahresansicht:
    def test_kachel_zeigt_gebucht_plus_plan(self) -> None:
        kachel = MonthTile(
            month=12,
            year=2026,
            actual_hours=35.5,
            target_hours=176.0,
            working_days=5,
            target_days=22,
            plan_hours=64.5,
        )
        text = kachel.render().plain
        assert "35,5h + 64,5h / 176h" in text
        assert "▒" in text

    def test_kachel_ohne_buchung_mit_plan(self) -> None:
        """Januar bei einem Plan ueber den Jahreswechsel."""
        text = MonthTile(month=1, year=2027, target_hours=160.0, target_days=20, plan_hours=16.0).render().plain
        assert "+ 16,0h / 160h" in text

    def test_kachel_ohne_plan_wie_bisher(self) -> None:
        text = MonthTile(month=12, year=2026, actual_hours=35.5, target_hours=176.0).render().plain
        assert " + " not in text
        assert "▒" not in text

    async def test_jahressumme_nennt_forecast_und_jahresprognose(self) -> None:
        class _Jahr(App[None]):
            def compose(self) -> ComposeResult:
                yield YearPanel(id="year-panel")

        app = _Jahr()
        async with app.run_test(size=(200, 50)) as pilot:
            panel = app.query_one(YearPanel)
            panel.set_year(2026, {12: {"actual": 35.5, "target": 176.0, "working_days": 5, "target_days": 22}})
            panel.set_plan({12: 64.5})
            await pilot.pause()
            text = panel._build_summary().plain
            assert panel.total_plan == 64.5
            # Der Plan muss auch in der Kachel ankommen, nicht nur in der Summe.
            assert "+ 64,5h" in panel.query_one("#month-tile-12", MonthTile).render().plain
        assert "Forecast: 100,0h" in text
        assert "Jahresprognose" in text
        assert "─── Forecast ───" not in text


def test_statusleiste_forecast_eintraege() -> None:
    texte = [f"{i.label} {i.value}" for i in forecast_items(98.75, 60.0, anonymized=False)]
    assert texte[0] == "Forecast 98,75h"
    assert "5.925,00" in texte[1]
    assert len(forecast_items(98.75, 0.0, anonymized=False)) == 1


def test_statusleiste_kompakt_fuer_die_jahresansicht() -> None:
    """Die Jahresleiste ist voll - Stunden und Betrag teilen sich einen Eintrag."""
    items = forecast_items(1900.75, 60.0, anonymized=False, compact=True)
    assert len(items) == 1
    assert items[0].value.startswith("1.900,75h / ")
    assert "114.045,00" in items[0].value
