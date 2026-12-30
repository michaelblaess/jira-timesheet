"""Tests fuer Buchungsarten (Rufbereitschaft, Notfalleinsatz)."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pytest

from ticketprofiler_tui.models.booking_category import (
    EMERGENCY_KEY,
    STANDBY_KEY,
    BookingCategory,
    JiraHours,
    default_categories,
    parse_categories,
    parse_ticket_categories,
)
from ticketprofiler_tui.models.settings import Settings
from ticketprofiler_tui.models.timesheet import Timesheet, TimesheetDay, WorklogEntry
from ticketprofiler_tui.services.booking import BookingResolver

RATE = 95.0
WORK_TICKET = "ABC-100"
STANDBY_TICKET = "ABC-200"
EMERGENCY_TICKET = "ABC-201"


def _entry(day: date, ticket: str, hours: float) -> WorklogEntry:
    return WorklogEntry(date=day, ticket=ticket, summary="", author="", budget="", hours=hours)


def _resolver() -> BookingResolver:
    return BookingResolver(
        default_categories(),
        {STANDBY_TICKET: STANDBY_KEY, EMERGENCY_TICKET: EMERGENCY_KEY},
    )


class TestBookingCategory:
    def test_standby_rechnet_verfuegbarkeit_hoch(self) -> None:
        standby = BookingCategory(STANDBY_KEY, "Rufbereitschaft", 0.25, JiraHours.BILLABLE)
        assert standby.actual_hours(2.0) == 8.0
        assert standby.billable_hours(2.0) == 2.0
        assert standby.amount(2.0, RATE) == 190.0

    def test_notfall_mit_echter_zeit_verdoppelt_den_betrag(self) -> None:
        emergency = BookingCategory(EMERGENCY_KEY, "Notfalleinsatz", 2.0, JiraHours.ACTUAL)
        assert emergency.actual_hours(4.0) == 4.0
        assert emergency.billable_hours(4.0) == 8.0
        assert emergency.amount(4.0, RATE) == 760.0

    def test_notfall_mit_umgerechneter_zeit(self) -> None:
        emergency = BookingCategory(EMERGENCY_KEY, "Notfalleinsatz", 2.0, JiraHours.BILLABLE)
        assert emergency.actual_hours(8.0) == 4.0
        assert emergency.amount(8.0, RATE) == 760.0


class TestSplit:
    def test_hundert_stunden_plus_vier_tage_rufbereitschaft(self) -> None:
        """100 h Arbeit + 4 Tage Rufbereitschaft (je 2 h) = 108 h, 10.260 EUR."""
        start = date(2026, 12, 1)
        days = [
            TimesheetDay(start + timedelta(days=i), [_entry(start + timedelta(days=i), WORK_TICKET, 5.0)])
            for i in range(20)
        ]
        standby_start = date(2026, 12, 27)
        days += [
            TimesheetDay(
                standby_start + timedelta(days=i), [_entry(standby_start + timedelta(days=i), STANDBY_TICKET, 2.0)]
            )
            for i in range(4)
        ]

        split = _resolver().split(days, RATE)

        assert split.work_hours == 100.0
        assert split.work_amount == 9500.0
        assert len(split.totals) == 1
        standby = split.totals[0]
        assert standby.category.key == STANDBY_KEY
        assert standby.days == 4
        assert standby.booked == 8.0
        assert standby.actual == 32.0
        assert standby.billable == 8.0
        assert standby.amount == 760.0
        assert split.billable_hours == 108.0
        assert split.total_amount == 10260.0

    def test_notfall_wird_getrennt_ausgewiesen(self) -> None:
        day = date(2026, 12, 29)
        days = [TimesheetDay(day, [_entry(day, STANDBY_TICKET, 2.0), _entry(day, EMERGENCY_TICKET, 3.0)])]

        split = _resolver().split(days, RATE)

        assert split.work_hours == 0.0
        assert [t.category.key for t in split.totals] == [STANDBY_KEY, EMERGENCY_KEY]
        assert split.totals[1].amount == 570.0
        assert split.total_amount == 760.0

    def test_ticketschluessel_ist_case_insensitiv(self) -> None:
        entry = _entry(date(2026, 12, 28), STANDBY_TICKET.lower(), 2.0)
        category = _resolver().category_for(entry)
        assert category is not None
        assert category.key == STANDBY_KEY

    def test_zuordnung_auf_geloeschte_art_zaehlt_als_arbeit(self) -> None:
        resolver = BookingResolver(default_categories(), {STANDBY_TICKET: "gibtesnicht"})
        day = date(2026, 12, 28)
        split = resolver.split([TimesheetDay(day, [_entry(day, STANDBY_TICKET, 2.0)])], RATE)
        assert split.work_hours == 2.0
        assert split.totals == ()
        assert resolver.unknown_assignments() == {STANDBY_TICKET: "gibtesnicht"}


class TestParsing:
    def test_fehlender_eintrag_liefert_vorgaben(self) -> None:
        assert [c.key for c in parse_categories(None)] == [STANDBY_KEY, EMERGENCY_KEY]

    def test_leere_liste_bleibt_leer(self) -> None:
        assert parse_categories([]) == []

    @pytest.mark.parametrize("factor", [0, -1, "abc", None, True])
    def test_ungueltiger_faktor_wird_verworfen(self, factor: object) -> None:
        assert parse_categories([{"key": "x", "factor": factor}]) == []

    def test_faktor_mit_komma(self) -> None:
        assert parse_categories([{"key": "x", "factor": "0,5"}])[0].factor == 0.5

    def test_doppelter_schluessel_wird_verworfen(self) -> None:
        parsed = parse_categories([{"key": "x", "factor": 1}, {"key": "X", "factor": 2}])
        assert [c.factor for c in parsed] == [1.0]

    def test_ticket_zuordnung_wird_normalisiert(self) -> None:
        assert parse_ticket_categories({" abc-200 ": "Standby", "": "x", "ABC-1": ""}) == {"ABC-200": STANDBY_KEY}


class TestSettingsRoundtrip:
    def test_buchungsarten_ueberleben_speichern_und_laden(self) -> None:
        settings = Settings()
        settings.booking_categories = [
            BookingCategory(STANDBY_KEY, "Bereitschaft", 0.5, JiraHours.BILLABLE, "AA00FF"),
        ]
        settings.ticket_categories = {STANDBY_TICKET: STANDBY_KEY}
        settings.save()

        loaded = Settings.load()

        assert loaded.booking_categories == settings.booking_categories
        assert loaded.ticket_categories == {STANDBY_TICKET: STANDBY_KEY}


class TestPercent:
    @pytest.mark.parametrize(("text", "factor"), [("25", 0.25), ("25 %", 0.25), ("12,5", 0.125), ("200", 2.0)])
    def test_prozent_wird_zum_faktor(self, text: str, factor: float) -> None:
        from ticketprofiler_tui.screens.settings_screen import parse_percent

        assert parse_percent(text) == factor

    @pytest.mark.parametrize("text", ["", "abc", "0", "-5"])
    def test_ungueltige_prozent(self, text: str) -> None:
        from ticketprofiler_tui.screens.settings_screen import parse_percent

        assert parse_percent(text) is None

    def test_faktor_als_prozent(self) -> None:
        from ticketprofiler_tui.models.booking_category import format_percent

        assert format_percent(0.25) == "25"
        assert format_percent(0.125) == "12,5"

    def test_tickets_werden_zerlegt(self) -> None:
        from ticketprofiler_tui.screens.settings_screen import split_tickets

        assert split_tickets("abc-1, ABC-2 abc-1,,") == ["ABC-1", "ABC-2"]


class TestSettingsDialog:
    """Der ganze Weg: Dialog oeffnen, aendern, speichern, wieder oeffnen, Datei lesen."""

    async def test_zuordnung_und_neue_art_kommen_an(self) -> None:
        from textual.widgets import Input, TabbedContent

        from ticketprofiler_tui.app import TicketProfilerApp
        from ticketprofiler_tui.i18n import load_locale
        from ticketprofiler_tui.screens.settings_screen import SettingsScreen

        load_locale("de")
        app = TicketProfilerApp()
        async with app.run_test(size=(140, 45)) as pilot:
            await pilot.pause()
            app.action_show_settings()
            await pilot.pause()
            screen = app.screen
            assert isinstance(screen, SettingsScreen)
            # Block 0 ist die Rufbereitschaft aus den Vorgaben.
            screen.query_one("#set-cat-tickets-0", Input).value = "abc-200"
            screen.query_one("#set-cat-factor-0", Input).value = "50"
            screen.query_one(TabbedContent).active = "settings-tab-booking"
            for _ in range(5):
                await pilot.pause()
            assert screen.query_one(TabbedContent).active == "settings-tab-booking"
            # Der Knopf steht unter den Bloecken - im Betrieb scrollt man hin.
            screen.query_one("#btn-add-category").scroll_visible(animate=False)
            await pilot.pause()
            await pilot.click("#btn-add-category")
            await pilot.pause()
            screen.query_one("#set-cat-label-2", Input).value = "Wochenenddienst"
            screen.query_one("#set-cat-factor-2", Input).value = "150"
            screen.query_one("#set-cat-tickets-2", Input).value = "ABC-300"
            await pilot.press("ctrl+s")
            await pilot.pause()
            # Ein abgefangener Fehler liesse den Fehlerdialog stehen und das
            # Speichern ins Leere laufen - deshalb ausdruecklich pruefen.
            assert not (Settings.SETTINGS_DIR / "last-crash.txt").is_file()

            app.action_show_settings()
            await pilot.pause()
            assert app.screen.query_one("#set-cat-tickets-0", Input).value == "ABC-200"
            assert app.screen.query_one("#set-cat-factor-0", Input).value == "50"
            assert app.screen.query_one("#set-cat-label-2", Input).value == "Wochenenddienst"

        loaded = Settings.load()
        assert [c.key for c in loaded.booking_categories] == [STANDBY_KEY, EMERGENCY_KEY, "wochenenddienst"]
        assert loaded.booking_categories[0].factor == 0.5
        assert loaded.booking_categories[2].factor == 1.5
        assert loaded.ticket_categories == {STANDBY_TICKET: STANDBY_KEY, "ABC-300": "wochenenddienst"}

    async def test_block_ohne_namen_wird_entfernt(self) -> None:
        from textual.widgets import Input

        from ticketprofiler_tui.app import TicketProfilerApp
        from ticketprofiler_tui.i18n import load_locale

        load_locale("de")
        app = TicketProfilerApp()
        async with app.run_test(size=(140, 45)) as pilot:
            await pilot.pause()
            app.action_show_settings()
            await pilot.pause()
            app.screen.query_one("#set-cat-label-1", Input).value = ""
            await pilot.press("ctrl+s")
            await pilot.pause()

        assert [c.key for c in Settings.load().booking_categories] == [STANDBY_KEY]


def _december() -> Timesheet:
    """100 h Arbeit an 20 Tagen plus vier Tage Rufbereitschaft zu je 2 h, Zuordnung eingetragen."""
    start = date(2026, 12, 1)
    days = [
        TimesheetDay(start + timedelta(days=i), [_entry(start + timedelta(days=i), WORK_TICKET, 5.0)])
        for i in range(20)
    ]
    standby_start = date(2026, 12, 27)
    days += [
        TimesheetDay(
            standby_start + timedelta(days=i), [_entry(standby_start + timedelta(days=i), STANDBY_TICKET, 2.0)]
        )
        for i in range(4)
    ]
    sheet = Timesheet(developer="", email="", date_from=start, date_to=date(2026, 12, 31), days=days)
    _resolver().assign(sheet.days)
    return sheet


class TestAnzeige:
    """Was im Monat zu sehen ist: Statusleiste, Kalender, Tabelle, Screenshot-Modus."""

    @pytest.fixture(autouse=True)
    def _deutsch(self) -> None:
        from ticketprofiler_tui.i18n import load_locale

        load_locale("de")

    def test_arbeitssummen_ohne_rufbereitschaft(self) -> None:
        sheet = _december()
        assert sheet.total_hours == 108.0
        assert sheet.work_hours == 100.0
        assert sheet.work_days == 20

    async def test_statusleiste_zeigt_rechnungssumme_und_topf(self) -> None:
        """Mit Notfalleinsatz, sonst ist die Pruefung blind.

        Bei der Rufbereitschaft stehen in Jira schon die umgerechneten Stunden -
        "alle Stunden x Satz" ergibt dort zufaellig denselben Betrag. Erst der
        Einsatz mit 200 % auf echte Zeit trennt die richtige von der alten
        Rechnung: 9.500 + 760 + 3 x 95 x 2 = 10.830 statt 111 x 95 = 10.545.
        """
        from textual.app import App, ComposeResult

        from ticketprofiler_tui.i18n import format_eur
        from ticketprofiler_tui.widgets.summary_panel import SummaryPanel

        class _Host(App[None]):
            def compose(self) -> ComposeResult:
                yield SummaryPanel(id="summary")

        sheet = _december()
        sheet.days[-1].entries.append(_entry(sheet.days[-1].date, EMERGENCY_TICKET, 3.0))
        _resolver().assign(sheet.days)

        async with _Host().run_test(size=(240, 10)) as pilot:
            panel = pilot.app.query_one(SummaryPanel)
            panel.update_timesheet(sheet, target_hours=100.0, hourly_rate=RATE, categories=default_categories())
            await pilot.pause()
            items = {item.label: item.value for item in panel._build_items()}

        assert items["Ist"] == "100,00h"
        assert items["Netto"] == format_eur(10830.0)
        assert "32h (8h)" in items["Rufbereitschaft"]
        assert format_eur(760.0) in items["Rufbereitschaft"]
        assert format_eur(570.0) in items["Notfalleinsatz"]

    def test_kalenderkachel_zeigt_verfuegbarkeit_statt_null(self) -> None:
        from ticketprofiler_tui.widgets.calendar_view import DayTile

        sheet = _december()
        day = next(d for d in sheet.days if d.date == date(2026, 12, 28))
        tile = DayTile(day.date, day_data=day, categories={c.key: c for c in default_categories()})
        plain = tile.render().plain

        assert "Rufbereitschaft 8h" in plain
        assert "0,00h" not in plain

    def test_tabelle_kennzeichnet_den_eintrag(self) -> None:
        from ticketprofiler_tui.widgets.timesheet_table import TimesheetTable

        entry = _december().days[-1].entries[0]
        standby = default_categories()[0]
        text = TimesheetTable()._entry_description(entry, standby).plain
        assert text.startswith("Rufbereitschaft (25 %, 8,00h)")

    def test_screenshot_modus_behaelt_die_buchungsart(self) -> None:
        from ticketprofiler_tui.services.anonymizer import anonymize_timesheet

        anon = anonymize_timesheet(_december())
        assert anon.work_hours == 100.0
        assert all(entry.ticket != STANDBY_TICKET for entry in anon.all_entries)


class TestManuelleEintraege:
    """Rufbereitschaft ohne Ticket: die Art steht am manuellen Eintrag selbst."""

    def test_art_ueberlebt_speichern_und_laden(self, tmp_path: Path) -> None:
        from ticketprofiler_tui.services.manual_entry_service import ManualEntry, ManualEntryService

        with ManualEntryService(db_path=tmp_path / "manual.db") as service:
            entry_id = service.add(
                ManualEntry(entry_date=date(2026, 12, 27), summary="Bereitschaft", hours=2.0, category=STANDBY_KEY)
            )
            loaded = service.get(entry_id)
            worklogs = service.worklogs_between(date(2026, 12, 1), date(2026, 12, 31))

        assert loaded is not None
        assert loaded.category == STANDBY_KEY
        assert worklogs[0].category == STANDBY_KEY

    def test_alte_datenbank_bekommt_die_spalte(self, tmp_path: Path) -> None:
        """Eine Datenbank aus der Zeit vor den Buchungsarten muss weiter lesbar sein."""
        import sqlite3

        from ticketprofiler_tui.services.manual_entry_service import ManualEntryService

        db = tmp_path / "alt.db"
        with sqlite3.connect(db) as conn:
            conn.execute(
                "CREATE TABLE manual_entries (id INTEGER PRIMARY KEY AUTOINCREMENT, entry_date TEXT NOT NULL,"
                " ticket TEXT NOT NULL DEFAULT '', summary TEXT NOT NULL DEFAULT '', hours REAL NOT NULL DEFAULT 0)"
            )
            conn.execute("INSERT INTO manual_entries (entry_date, summary, hours) VALUES ('2026-12-01', 'alt', 3)")
        with ManualEntryService(db_path=db) as service:
            entries = service.entries_between(date(2026, 12, 1), date(2026, 12, 31))
        assert [(e.summary, e.category) for e in entries] == [("alt", "")]

    def test_manuelle_art_schlaegt_die_ticketzuordnung(self) -> None:
        day = date(2026, 12, 28)
        entry = _entry(day, STANDBY_TICKET, 3.0)
        entry.manual = True
        entry.category = EMERGENCY_KEY
        split = _resolver().split([TimesheetDay(day, [entry])], RATE)
        assert [t.category.key for t in split.totals] == [EMERGENCY_KEY]

    async def test_dialog_liefert_die_gewaehlte_art(self) -> None:
        from textual.app import App
        from textual.widgets import Input, Select

        from ticketprofiler_tui.i18n import load_locale
        from ticketprofiler_tui.screens.manual_entry_screen import ManualEntryResult, ManualEntryScreen

        load_locale("de")
        results: list[ManualEntryResult | None] = []

        class _Host(App[None]):
            def on_mount(self) -> None:
                screen = ManualEntryScreen(default_date=date(2026, 12, 27), categories=default_categories())
                self.push_screen(screen, callback=results.append)

        async with _Host().run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            screen = pilot.app.screen
            screen.query_one("#manual-summary", Input).value = "Rufbereitschaft Feiertage"
            screen.query_one("#manual-hours", Input).value = "2"
            screen.query_one("#manual-category", Select).value = STANDBY_KEY
            await pilot.pause()
            await pilot.press("ctrl+s")
            await pilot.pause()

        assert results and results[0] is not None
        assert results[0].entry.category == STANDBY_KEY


class TestJahr:
    def test_monat_wird_aufgeteilt(self) -> None:
        entries = [_entry(date(2026, 12, 1), WORK_TICKET, 8.0)] + [
            _entry(date(2026, 12, 27) + timedelta(days=i), STANDBY_TICKET, 2.0) for i in range(4)
        ]
        split = _resolver().split_entries(entries, RATE)
        assert split.work_hours == 8.0
        assert split.totals[0].days == 4
        assert split.totals[0].actual == 32.0

    def test_jahressummen_werden_zusammengefasst(self) -> None:
        from ticketprofiler_tui.services.booking import merge_totals

        dezember = _resolver().split_entries([_entry(date(2026, 12, 28), STANDBY_TICKET, 2.0)], RATE).totals
        januar = _resolver().split_entries([_entry(date(2027, 1, 2), STANDBY_TICKET, 2.0)], RATE).totals
        merged = merge_totals([dezember, januar])
        assert len(merged) == 1
        assert (merged[0].days, merged[0].actual, merged[0].amount) == (2, 16.0, 380.0)

    async def test_jahresansicht_rechnet_den_topf_getrennt(self) -> None:
        from textual.app import App, ComposeResult

        from ticketprofiler_tui.i18n import format_eur, load_locale
        from ticketprofiler_tui.widgets.year_panel import MonthTile, YearPanel

        load_locale("de")
        booking = (
            _resolver()
            .split_entries(
                [_entry(date(2026, 12, 27) + timedelta(days=i), STANDBY_TICKET, 2.0) for i in range(4)], RATE
            )
            .totals
        )

        class _Jahr(App[None]):
            def compose(self) -> ComposeResult:
                yield YearPanel(id="year-panel")

        async with _Jahr().run_test(size=(200, 50)) as pilot:
            panel = pilot.app.query_one(YearPanel)
            month = {"actual": 100.0, "target": 168.0, "working_days": 20, "target_days": 21, "booking": booking}
            panel.set_year(2026, {12: month}, max_yearly_hours=1720.0, hourly_rate=RATE)
            await pilot.pause()
            summary = panel._build_summary().plain
            tile = panel.query_one("#month-tile-12", MonthTile).render().plain

        assert panel.total_hours == 100.0
        assert "Rufbereitschaft 32h" in tile
        assert format_eur(10260.0) in summary
        assert "Rufbereitschaft: 4 T · 32h (8h)" in summary


class TestPlanung:
    def test_rufbereitschaft_wird_auch_am_wochenende_geplant(self) -> None:
        from ticketprofiler_tui.services.forecast import BookingPlan, build_booking_forecast

        plan = BookingPlan(STANDBY_KEY, date(2026, 12, 27), date(2026, 12, 30), 8.0)
        forecast = build_booking_forecast(plan, today=date(2026, 12, 16))
        # 27.12.2026 ist ein Sonntag - die Arbeitsplanung wuerde ihn ueberspringen.
        assert date(2026, 12, 27).weekday() == 6
        assert sorted(forecast) == [date(2026, 12, 27) + timedelta(days=i) for i in range(4)]
        assert sum(forecast.values()) == 32.0

    def test_betrag_einer_geplanten_verfuegbarkeit(self) -> None:
        standby, emergency = default_categories()
        assert standby.amount_for_actual(32.0, RATE) == 760.0
        assert emergency.amount_for_actual(3.0, RATE) == 570.0

    async def test_dialog_liefert_die_zusatzplanung(self) -> None:
        from textual.app import App
        from textual.widgets import Input, Select

        from ticketprofiler_tui.i18n import load_locale
        from ticketprofiler_tui.screens.forecast_screen import ForecastScreen
        from ticketprofiler_tui.services.forecast import ForecastPlan

        load_locale("de")
        results: list[ForecastPlan | None] = []

        class _Host(App[None]):
            def on_mount(self) -> None:
                screen = ForecastScreen(
                    start=date(2026, 12, 16),
                    end=date(2026, 12, 23),
                    hours_per_day=8.0,
                    categories=default_categories(),
                )
                self.push_screen(screen, callback=results.append)

        async with _Host().run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            screen = pilot.app.screen
            # Der Speichern-Knopf muss auch mit den zusaetzlichen Zeilen im Bild sein.
            button = screen.query_one("#forecast-show")
            assert button.region.bottom <= screen.size.height
            screen.query_one("#forecast-booking", Select).value = STANDBY_KEY
            screen.query_one("#forecast-booking-start", Input).value = "27.12.2026"
            screen.query_one("#forecast-booking-end", Input).value = "30.12.2026"
            await pilot.pause()
            await pilot.press("ctrl+s")
            await pilot.pause()

        assert results and results[0] is not None
        booking = results[0].booking
        assert booking is not None
        assert (booking.category, booking.start, booking.end, booking.hours_per_day) == (
            STANDBY_KEY,
            date(2026, 12, 27),
            date(2026, 12, 30),
            8.0,
        )

    def test_kachel_zeigt_geplante_bereitschaft_am_sonntag(self) -> None:
        from ticketprofiler_tui.i18n import load_locale
        from ticketprofiler_tui.widgets.calendar_view import DayTile

        load_locale("de")
        tile = DayTile(date(2026, 12, 27), booking_plan=(default_categories()[0], 8.0))
        assert "Plan Rufbereitschaft 8h" in tile.render().plain


class TestExport:
    def test_spalte_art_nur_mit_buchungsart(self) -> None:
        from ticketprofiler_tui.services.markdown_exporter import MarkdownExporter

        labels = {c.key: c.label for c in default_categories()}
        mit = MarkdownExporter(category_labels=labels).render(_december())
        start = date(2026, 12, 1)
        ohne_art = Timesheet(
            developer="",
            email="",
            date_from=start,
            date_to=date(2026, 12, 31),
            days=[TimesheetDay(start, [_entry(start, WORK_TICKET, 8.0)])],
        )
        ohne = MarkdownExporter(category_labels=labels).render(ohne_art)

        kopf_mit = next(line for line in mit.splitlines() if line.startswith("| KW"))
        kopf_ohne = next(line for line in ohne.splitlines() if line.startswith("| KW"))
        assert "| Art |" in kopf_mit
        assert "| Art |" not in kopf_ohne
        assert "| Rufbereitschaft |" in mit

    def test_json_traegt_schluessel_und_namen(self) -> None:
        from ticketprofiler_tui.services.json_exporter import JsonExporter

        exporter = JsonExporter(category_labels={c.key: c.label for c in default_categories()})
        daten = exporter._entry(_december().days[-1].entries[0])
        assert (daten["category"], daten["category_label"]) == (STANDBY_KEY, "Rufbereitschaft")

    async def test_liste_zeigt_spalte_art_nur_bei_bedarf(self) -> None:
        from textual.app import App, ComposeResult

        from ticketprofiler_tui.i18n import load_locale
        from ticketprofiler_tui.models.export_column import CATEGORY_KEY
        from ticketprofiler_tui.widgets.timesheet_table import TimesheetTable

        load_locale("de")

        class _Host(App[None]):
            def compose(self) -> ComposeResult:
                yield TimesheetTable(id="table")

        async with _Host().run_test(size=(200, 40)) as pilot:
            table = pilot.app.query_one(TimesheetTable)
            table.set_categories(default_categories())
            start = date(2026, 12, 1)
            table.load_timesheet(
                Timesheet("", "", start, date(2026, 12, 31), [TimesheetDay(start, [_entry(start, WORK_TICKET, 8.0)])])
            )
            await pilot.pause()
            ohne = list(table._visible_keys)
            table.load_timesheet(_december())
            await pilot.pause()
            mit = list(table._visible_keys)

        assert CATEGORY_KEY not in ohne
        assert CATEGORY_KEY in mit


class TestEchteApp:
    """Die Verdrahtung in der App: Zuordnung, Zusatzplanung, Leiste - ohne Jira."""

    async def test_monat_mit_rufbereitschaft_und_zusatzplanung(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from ticketprofiler_tui.app import TicketProfilerApp
        from ticketprofiler_tui.i18n import format_eur, load_locale
        from ticketprofiler_tui.services.forecast import BookingPlan, ForecastPlan
        from ticketprofiler_tui.widgets.calendar_view import CalendarView
        from ticketprofiler_tui.widgets.summary_panel import SummaryPanel

        load_locale("de")
        settings = Settings()
        settings.hourly_rate = RATE
        settings.ticket_categories = {STANDBY_TICKET: STANDBY_KEY}
        settings.save()

        app = TicketProfilerApp()
        async with app.run_test(size=(220, 50)) as pilot:
            await pilot.pause()
            # Gestellter Monat statt Jira-Abruf: Arbeit bis zum 26., Bereitschaft
            # am 27. schon gebucht, 28. bis 30. nur geplant.
            sheet = _december()
            for day in sheet.days:
                for entry in day.entries:
                    entry.category = ""
            sheet.days = [d for d in sheet.days if d.date <= date(2026, 12, 27)]
            app._timesheet = sheet
            app._apply_booking_categories()
            summary = app.query_one(SummaryPanel)
            summary.update_timesheet(sheet, hourly_rate=RATE, categories=app._settings.booking_categories)

            monkeypatch.setattr("ticketprofiler_tui.app.date", _FixedDate)
            app._on_forecast_chosen(
                ForecastPlan(
                    date(2026, 12, 16),
                    date(2026, 12, 16),
                    0.25,
                    booking=BookingPlan(STANDBY_KEY, date(2026, 12, 27), date(2026, 12, 30), 8.0),
                )
            )
            await pilot.pause()
            items = {item.label: item.value for item in summary._build_items()}
            cal = app.query_one(CalendarView)
            planned = sorted(cal._booking_forecast)

        assert not (Settings.SETTINGS_DIR / "last-crash.txt").is_file()
        assert sheet.days[-1].entries[0].category == STANDBY_KEY
        # Der 27. ist gebucht (8 h verfuegbar), also bleiben drei Tage offen.
        assert planned == [date(2026, 12, 27) + timedelta(days=i) for i in range(4)]
        # Arbeit ist am 16. schon gebucht, der Arbeitsplan hat also keinen Rest.
        # 100 h x 95 + 1 Tag Bereitschaft gebucht (190) + 3 Tage geplant (570)
        # = 10.260 - dieselbe Summe wie mit vier gebuchten Tagen.
        assert items["Forecast netto"] == format_eur(10260.0)


class _FixedDate(date):
    """Heute ist der 16.12.2026 - der Test haengt so nicht am echten Datum."""

    @classmethod
    def today(cls) -> _FixedDate:
        return cls(2026, 12, 16)
