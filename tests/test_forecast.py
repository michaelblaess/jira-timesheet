"""Planungsmodus: Tages-Forecast in der Monatsansicht, ohne Speichern."""

from __future__ import annotations

from datetime import date

import pytest
from textual.app import App, ComposeResult
from textual.widgets import Input, Static
from textual_widgets import DatePickerScreen

from ticketprofiler_tui.app import TicketProfilerApp
from ticketprofiler_tui.i18n import load_locale
from ticketprofiler_tui.models.timesheet import Timesheet, TimesheetDay, WorklogEntry
from ticketprofiler_tui.screens.forecast_screen import ForecastScreen, parse_date
from ticketprofiler_tui.services.forecast import ForecastPlan, build_forecast, open_rest, rest_in_month, total_rest
from ticketprofiler_tui.services.holiday_service import HolidayService
from ticketprofiler_tui.widgets.calendar_view import FORECAST_ARROW, CalendarView, DayTile, WeekSummaryTile
from ticketprofiler_tui.widgets.summary_panel import SummaryPanel

# Fester Stichtag statt date.today() - sonst haengt der Test am Kalender.
HEUTE = date(2026, 12, 7)
SACHSEN = HolidayService("SN").is_workday


@pytest.fixture(autouse=True)
def _deutsch() -> None:
    load_locale("de")


class TestBerechnung:
    def test_heute_zeigt_den_vollen_tagesplan(self) -> None:
        """Michaels Einwand: am 7.12. muss 8,00h stehen, nicht der Rest von 7,25h."""
        plan = ForecastPlan(HEUTE, date(2026, 12, 16), 8.0)
        assert build_forecast(plan, SACHSEN, HEUTE)[HEUTE] == 8.0

    def test_dezember_bis_zum_16(self) -> None:
        """Der Fall, aus dem der Planungsmodus entstand: 0,75 h gebucht, Rest bis 16.12."""
        plan = ForecastPlan(HEUTE, date(2026, 12, 16), 8.0)
        forecast = build_forecast(plan, SACHSEN, HEUTE)
        assert rest_in_month(forecast, {HEUTE: 0.75}, 2026, 12) == 63.25

    def test_letzter_tag_mit_eigenem_wert(self) -> None:
        plan = ForecastPlan(HEUTE, date(2026, 12, 18), 8.0, last_day_hours=4.0)
        forecast = build_forecast(plan, SACHSEN, HEUTE)
        assert forecast[date(2026, 12, 18)] == 4.0
        assert rest_in_month(forecast, {HEUTE: 0.75}, 2026, 12) == 75.25

    def test_wochenende_und_feiertag_fallen_raus(self) -> None:
        # 24.12. bis 28.12.2026: Do Arbeitstag, Fr Feiertag, Sa (2. Weihnachtstag) und So frei, Mo Arbeitstag.
        plan = ForecastPlan(date(2026, 12, 24), date(2026, 12, 28), 8.0)
        forecast = build_forecast(plan, SACHSEN, HEUTE)
        assert sorted(forecast) == [date(2026, 12, 24), date(2026, 12, 28)]

    def test_vergangenheit_bekommt_keinen_forecast(self) -> None:
        plan = ForecastPlan(date(2026, 12, 1), date(2026, 12, 8), 8.0)
        forecast = build_forecast(plan, SACHSEN, HEUTE)
        assert sorted(forecast) == [HEUTE, date(2026, 12, 8)]

    def test_ueberbuchter_tag_hat_keinen_rest(self) -> None:
        assert open_rest(8.0, 9.5) == 0.0
        assert open_rest(8.0, 0.75) == 7.25

    def test_gesamtrest_gleich_monatsrest_im_selben_monat(self) -> None:
        """Beide Logzeilen nennen dieselbe Zahl: 63,25 h, nicht 64,00 h und 63,25 h."""
        plan = ForecastPlan(HEUTE, date(2026, 12, 16), 8.0)
        forecast = build_forecast(plan, SACHSEN, HEUTE)
        gebucht = {HEUTE: 0.75}
        assert total_rest(forecast, gebucht) == 63.25
        assert total_rest(forecast, gebucht) == rest_in_month(forecast, gebucht, 2026, 12)

    def test_rest_nur_fuer_den_monat(self) -> None:
        werte = {date(2026, 12, 30): 8.0, date(2027, 1, 4): 8.0}
        assert rest_in_month(werte, {}, 2026, 12) == 8.0


class TestStatusleiste:
    def _text(self, panel: SummaryPanel) -> str:
        return " ".join(f"{i.label} {i.value}" for i in panel._build_items())

    def _panel(self) -> SummaryPanel:
        tag = TimesheetDay(
            date=HEUTE,
            entries=[WorklogEntry(date=HEUTE, ticket="PROJ-1", summary="x", author="x", budget="", hours=35.5)],
        )
        ts = Timesheet(developer="x", email="", date_from=date(2026, 12, 1), date_to=date(2026, 12, 31), days=[tag])
        panel = SummaryPanel()
        panel._timesheet = ts
        panel._hourly_rate = 60.0
        return panel

    def test_forecast_stunden_und_betrag(self) -> None:
        panel = self._panel()
        panel._forecast_rest = 63.25
        text = self._text(panel)
        assert "Forecast 98,75h" in text
        assert "Forecast netto 5.925,00" in text

    def test_ohne_planung_kein_forecast(self) -> None:
        assert "Forecast" not in self._text(self._panel())

    def test_anonymisiert_ohne_betrag(self) -> None:
        panel = self._panel()
        panel._forecast_rest = 63.25
        panel._anonymized = True
        assert "5.925" not in self._text(panel)


class TestKacheln:
    def test_tageskachel_zeigt_plan(self) -> None:
        text = DayTile(day_date=date(2026, 12, 8), forecast_hours=8.0).render().plain
        assert "Plan 8,00h" in text

    def test_tageskachel_mit_buchung_zeigt_den_tagesplan(self) -> None:
        eintrag = WorklogEntry(date=HEUTE, ticket="PROJ-1", summary="x", author="x", budget="", hours=0.75)
        tag = TimesheetDay(date=HEUTE, entries=[eintrag])
        text = DayTile(day_date=HEUTE, day_data=tag, forecast_hours=8.0).render().plain
        assert "0,75h" in text
        assert "Plan 8,00h" in text

    def test_ohne_plan_keine_zeile(self) -> None:
        assert "Plan" not in DayTile(day_date=date(2026, 12, 8)).render().plain

    def test_wochenkachel_rechnet_mit_plan(self) -> None:
        text = WeekSummaryTile(week_hours=0.75, week_number=50, target_hours=40.0, forecast_hours=39.25)
        plain = text.render().plain
        assert f"{FORECAST_ARROW}40,00h" in plain
        # Gebucht plus geplant trifft das Soll - keine Abweichung mehr.
        assert "-" not in plain

    def test_wochenkachel_ohne_plan_wie_bisher(self) -> None:
        plain = WeekSummaryTile(week_hours=0.75, week_number=50, target_hours=40.0).render().plain
        assert FORECAST_ARROW not in plain
        assert "-39,25h" in plain


class _Kalender(App[None]):
    def compose(self) -> ComposeResult:
        yield CalendarView(hours_per_day=8.0)


async def test_kalender_behaelt_plan_beim_neuladen() -> None:
    ts = Timesheet(developer="x", email="", date_from=date(2026, 12, 1), date_to=date(2026, 12, 31))
    app = _Kalender()
    async with app.run_test(size=(160, 50)) as pilot:
        cal = app.query_one(CalendarView)
        cal.load_timesheet(ts)
        cal.set_forecast({date(2026, 12, 8): 8.0, date(2026, 12, 9): 8.0})
        await pilot.pause()
        # Ein spaeteres Neuladen (Anonymisieren, Abruf) darf die Planung nicht verlieren.
        cal.load_timesheet(ts)
        await pilot.pause()
        geplant = {k._date: k.forecast_hours for k in cal.query(DayTile) if k.forecast_hours}
        assert geplant == {date(2026, 12, 8): 8.0, date(2026, 12, 9): 8.0}
        assert any(k.has_class("forecast") for k in cal.query(DayTile))
        cal.set_forecast({})
        await pilot.pause()
        assert not any(k.forecast_hours for k in cal.query(DayTile))


async def test_wochensumme_zaehlt_gebuchtes_nicht_doppelt() -> None:
    """0,75 h gebucht und 8 h Plan am selben Tag ergeben 8 h, nicht 8,75 h."""
    eintrag = WorklogEntry(date=HEUTE, ticket="PROJ-1", summary="x", author="x", budget="", hours=0.75)
    ts = Timesheet(
        developer="x",
        email="",
        date_from=date(2026, 12, 1),
        date_to=date(2026, 12, 31),
        days=[TimesheetDay(date=HEUTE, entries=[eintrag])],
    )
    app = _Kalender()
    async with app.run_test(size=(160, 50)) as pilot:
        cal = app.query_one(CalendarView)
        cal.load_timesheet(ts)
        cal.set_forecast({HEUTE: 8.0, date(2026, 12, 8): 8.0})
        await pilot.pause()
        kw50 = [k.render().plain for k in cal.query(WeekSummaryTile) if "KW 50" in k.render().plain]
    assert f"{FORECAST_ARROW}16,00h" in kw50[0]


class _Dialog(App[None]):
    def __init__(self) -> None:
        super().__init__()
        self.ergebnis: ForecastPlan | None = None

    def on_mount(self) -> None:
        self.push_screen(ForecastScreen(HEUTE, date(2026, 12, 31), 8.0), self._fertig)

    def _fertig(self, ergebnis: ForecastPlan | None) -> None:
        self.ergebnis = ergebnis


async def test_dialog_liefert_plan() -> None:
    app = _Dialog()
    async with app.run_test(size=(120, 40)) as pilot:
        app.screen.query_one("#forecast-end", Input).value = "16.12.2026"
        app.screen.query_one("#forecast-last", Input).value = "4"
        await pilot.press("ctrl+s")
        await pilot.pause()
    assert app.ergebnis == ForecastPlan(HEUTE, date(2026, 12, 16), 8.0, 4.0)


async def test_dialog_lehnt_umgekehrten_zeitraum_ab() -> None:
    app = _Dialog()
    async with app.run_test(size=(120, 40)) as pilot:
        app.screen.query_one("#forecast-end", Input).value = "01.12.2026"
        await pilot.press("ctrl+s")
        await pilot.pause()
        fehler = str(app.screen.query_one("#forecast-error", Static).render())
        assert "vor dem Start" in fehler
    assert app.ergebnis is None


async def test_dialog_ohne_aenderung_abbrechen() -> None:
    app = _Dialog()
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.press("escape")
        await pilot.pause()
    assert app.ergebnis is None


class _DialogVorbelegt(App[None]):
    def on_mount(self) -> None:
        self.push_screen(ForecastScreen(HEUTE, date(2026, 12, 18), 8.0, last_day_hours=4.0))


async def test_dialog_uebernimmt_letzte_eingaben() -> None:
    """Nach dem Ausschalten per Taste bleiben die Werte als Vorbelegung."""
    app = _DialogVorbelegt()
    async with app.run_test(size=(120, 40)):
        assert app.screen.query_one("#forecast-end", Input).value == "18.12.2026"
        assert app.screen.query_one("#forecast-last", Input).value == "4,00"


async def test_datum_im_stundenfeld_bekommt_eigene_meldung() -> None:
    """Michael trug ins Feld fuer den letzten Tag ein Datum ein - die Meldung muss darauf zeigen."""
    app = _Dialog()
    async with app.run_test(size=(120, 40)) as pilot:
        app.screen.query_one("#forecast-last", Input).value = "16.12.2026"
        await pilot.press("ctrl+s")
        await pilot.pause()
        fehler = str(app.screen.query_one("#forecast-error", Static).render())
        assert "letzten Tag" in fehler
    assert app.ergebnis is None


async def test_kalender_setzt_das_enddatum() -> None:
    app = _Dialog()
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.click("#forecast-pick-end")
        await pilot.pause()
        assert isinstance(app.screen, DatePickerScreen)
        app.screen.dismiss("2026-12-18")
        await pilot.pause()
        assert app.screen.query_one("#forecast-end", Input).value == "18.12.2026"
        # Der Start bleibt, wie er war.
        assert app.screen.query_one("#forecast-start", Input).value == "07.12.2026"


def test_datum_deutsch_und_iso() -> None:
    assert parse_date("16.12.2026") == date(2026, 12, 16)
    assert parse_date("2026-12-16") == date(2026, 12, 16)
    assert parse_date("31.02.2026") is None
    assert parse_date("") is None


def _footer_text(app: TicketProfilerApp) -> set[str]:
    """Beschriftungen aller Bindungen der Aktion "forecast"."""
    return {
        binding.description
        for bindings in app._bindings.key_to_bindings.values()
        for binding in bindings
        if binding.action == "forecast"
    }


async def test_taste_schaltet_die_planung_aus_und_merkt_sie() -> None:
    """Toggle im Footer: mit aktiver Planung entfernt dieselbe Taste sie wieder."""
    app = TicketProfilerApp()
    async with app.run_test() as pilot:
        await pilot.pause()
        assert _footer_text(app) == {"Forecast"}
        plan = ForecastPlan(HEUTE, date(2026, 12, 16), 8.0)
        app._forecast_plan = plan
        app._update_forecast_label()
        assert _footer_text(app) == {"Forecast aus"}

        app.action_forecast()
        await pilot.pause()
        assert app._forecast_plan is None
        assert app._forecast_last == plan
        assert _footer_text(app) == {"Forecast"}
