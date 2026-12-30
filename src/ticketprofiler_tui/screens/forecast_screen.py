"""Dialog für den Planungsmodus (Tages-Forecast ohne Speichern)."""

from __future__ import annotations

import contextlib
from datetime import date

from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Input, Label, Select, Static
from textual_widgets import DatePickerScreen

from ticketprofiler_tui.i18n import format_number, t
from ticketprofiler_tui.models.booking_category import BookingCategory
from ticketprofiler_tui.services.duration import parse_hours
from ticketprofiler_tui.services.forecast import BookingPlan, ForecastPlan


def parse_date(raw: str) -> date | None:
    """Liest ein Datum als TT.MM.JJJJ oder ISO, None bei ungültiger Eingabe."""
    raw = raw.strip()
    if not raw:
        return None
    parts = raw.split(".")
    try:
        if len(parts) == 3:
            day, month, year = (int(p) for p in parts)
            return date(year, month, day)
        return date.fromisoformat(raw)
    except ValueError:
        return None


class ForecastScreen(ModalScreen[ForecastPlan | None]):
    """Fragt Zeitraum und Stunden je Tag ab. Gibt None bei Abbruch zurück.

    Ausgeschaltet wird die Planung über dieselbe Taste im Footer, nicht hier.
    """

    DEFAULT_CSS = """
    ForecastScreen {
        align: center middle;
    }

    ForecastScreen > Vertical {
        width: 76;
        max-width: 90%;
        height: auto;
        background: $surface;
        border: thick $accent;
        padding: 1 2;
    }

    ForecastScreen #forecast-title {
        text-align: center;
        text-style: bold;
        color: $accent;
        margin-bottom: 1;
    }

    ForecastScreen .forecast-row {
        height: 3;
    }

    ForecastScreen .forecast-row Label {
        width: 22;
        padding: 1 1;
    }

    ForecastScreen .forecast-row Input,
    ForecastScreen .forecast-row Select {
        width: 1fr;
    }

    ForecastScreen .forecast-hint {
        color: $text-muted;
        padding: 0 1;
        height: auto;
    }

    ForecastScreen .forecast-row .forecast-pick {
        width: auto;
        margin-left: 1;
    }

    ForecastScreen #forecast-error {
        color: $error;
        height: auto;
        padding: 0 1;
    }

    ForecastScreen #forecast-buttons {
        height: 3;
        align: center middle;
        margin-top: 1;
    }

    ForecastScreen #forecast-buttons Button {
        margin: 0 1;
    }
    """

    BINDINGS = [
        Binding("escape", "cancel", "Esc"),
        Binding("ctrl+s", "show", "Ctrl+S"),
    ]

    def __init__(
        self,
        start: date,
        end: date,
        hours_per_day: float,
        last_day_hours: float | None = None,
        categories: list[BookingCategory] | None = None,
        booking: BookingPlan | None = None,
        availability_per_day: float = 8.0,
    ) -> None:
        super().__init__()
        self._start = start
        self._end = end
        self._hours_per_day = hours_per_day
        self._last_day_hours = last_day_hours
        self._categories = list(categories or [])
        self._booking = booking
        self._availability = availability_per_day

    def compose(self) -> ComposeResult:
        """Baut Titel, Eingabefelder und Buttonleiste."""
        with Vertical():
            yield Static(t("forecast.title"), id="forecast-title")
            with Horizontal(classes="forecast-row"):
                yield Label(t("forecast.start"))
                yield Input(value=f"{self._start:%d.%m.%Y}", placeholder="TT.MM.JJJJ", id="forecast-start")
                yield Button(t("manual.pick_date"), id="forecast-pick-start", classes="forecast-pick")
            with Horizontal(classes="forecast-row"):
                yield Label(t("forecast.end"))
                yield Input(value=f"{self._end:%d.%m.%Y}", placeholder="TT.MM.JJJJ", id="forecast-end")
                yield Button(t("manual.pick_date"), id="forecast-pick-end", classes="forecast-pick")
            with Horizontal(classes="forecast-row"):
                yield Label(t("forecast.hours"))
                yield Input(value=format_number(self._hours_per_day), id="forecast-hours")
            with Horizontal(classes="forecast-row"):
                yield Label(t("forecast.last_day"))
                last = "" if self._last_day_hours is None else format_number(self._last_day_hours)
                yield Input(value=last, placeholder=t("forecast.last_day_ph"), id="forecast-last")
            if self._categories:
                yield from self._booking_rows()
            yield Static("", id="forecast-error")
            with Horizontal(id="forecast-buttons"):
                yield Button(t("forecast.btn_show"), variant="primary", id="forecast-show")
                yield Button(t("common.btn_cancel"), variant="default", id="forecast-cancel")

    def _booking_rows(self) -> ComposeResult:
        """Zusaetzliche Planung einer Buchungsart (Rufbereitschaft usw.)."""
        booking = self._booking
        keys = {category.key for category in self._categories}
        selected = booking.category if booking is not None and booking.category in keys else ""
        options = [(t("forecast.booking_none"), "")]
        options += [(category.label, category.key) for category in self._categories]
        with Horizontal(classes="forecast-row"):
            yield Label(t("forecast.booking"))
            yield Select(options, value=selected, allow_blank=False, id="forecast-booking")
        with Horizontal(classes="forecast-row"):
            yield Label(t("forecast.booking_start"))
            start = f"{booking.start:%d.%m.%Y}" if booking is not None else ""
            yield Input(value=start, placeholder="TT.MM.JJJJ", id="forecast-booking-start")
        with Horizontal(classes="forecast-row"):
            yield Label(t("forecast.booking_end"))
            end = f"{booking.end:%d.%m.%Y}" if booking is not None else ""
            yield Input(value=end, placeholder="TT.MM.JJJJ", id="forecast-booking-end")
        yield Static(
            t("forecast.booking_hint", hours=format_number(self._availability)),
            classes="forecast-hint",
        )

    def _read_booking(self) -> BookingPlan | None | str:
        """Liest die Zusatzplanung.

        Returns:
            Den Plan, None ohne Zusatzplanung, oder einen Fehlertext.
        """
        if not self._categories:
            return None
        value = self.query_one("#forecast-booking", Select).value
        if not isinstance(value, str) or not value:
            return None
        start = parse_date(self.query_one("#forecast-booking-start", Input).value)
        end = parse_date(self.query_one("#forecast-booking-end", Input).value)
        if start is None or end is None:
            return t("forecast.err_booking_date")
        if end < start:
            return t("forecast.err_range")
        return BookingPlan(value, start, end, self._availability)

    def on_mount(self) -> None:
        """Fokus auf das Enddatum - der Start ist meist schon richtig."""
        with contextlib.suppress(Exception):
            self.set_focus(self.query_one("#forecast-end", Input))

    @on(Button.Pressed, "#forecast-show")
    def _on_show_pressed(self) -> None:
        self.action_show()

    @on(Button.Pressed, ".forecast-pick")
    def _on_pick_pressed(self, event: Button.Pressed) -> None:
        """Öffnet den Kalender für das Datumsfeld neben dem Button."""
        field_id = "forecast-start" if event.button.id == "forecast-pick-start" else "forecast-end"
        field = self.query_one(f"#{field_id}", Input)
        current = parse_date(field.value) or date.today()

        def _picked(selected: str | None) -> None:
            if not selected:
                return
            with contextlib.suppress(ValueError):
                field.value = f"{date.fromisoformat(selected):%d.%m.%Y}"

        self.app.push_screen(DatePickerScreen(initial_date=current.isoformat()), callback=_picked)

    @on(Button.Pressed, "#forecast-cancel")
    def _on_cancel_pressed(self) -> None:
        self.action_cancel()

    def action_cancel(self) -> None:
        """Bricht ab, die bisherige Planung bleibt."""
        self.dismiss(None)

    def action_show(self) -> None:
        """Prüft die Eingaben und gibt die Planung zurück."""
        start = parse_date(self.query_one("#forecast-start", Input).value)
        end = parse_date(self.query_one("#forecast-end", Input).value)
        if start is None or end is None:
            self._show_error(t("forecast.err_date"))
            return
        if end < start:
            self._show_error(t("forecast.err_range"))
            return

        hours = parse_hours(self.query_one("#forecast-hours", Input).value)
        if hours is None or hours <= 0:
            self._show_error(t("forecast.err_hours"))
            return

        last_raw = self.query_one("#forecast-last", Input).value.strip()
        last_hours: float | None = None
        if last_raw:
            last_hours = parse_hours(last_raw)
            if last_hours is None or last_hours <= 0:
                self._show_error(t("forecast.err_last_hours"))
                return

        booking = self._read_booking()
        if isinstance(booking, str):
            self._show_error(booking)
            return

        self.dismiss(ForecastPlan(start, end, hours, last_hours, booking))

    def _show_error(self, message: str) -> None:
        """Zeigt eine Fehlermeldung unter den Feldern."""
        with contextlib.suppress(Exception):
            self.query_one("#forecast-error", Static).update(message)
