"""Kalenderansicht — Monatskalender mit Tages-Kacheln."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from rich.text import Text
from textual.app import ComposeResult
from textual.containers import Horizontal, VerticalScroll
from textual.widget import Widget
from textual.widgets import Static

from ticketprofiler_tui.i18n import format_number, t
from ticketprofiler_tui.models.booking_category import BookingCategory
from ticketprofiler_tui.models.timesheet import Timesheet, TimesheetDay
from ticketprofiler_tui.services.forecast import open_rest
from ticketprofiler_tui.widgets.booking_style import category_color, compact_hours
from ticketprofiler_tui.widgets.overtime import format_delta

# Pfeil vor der Wochensumme inklusive Planung. Die Kachel ist nur 9 Zeichen breit,
# ein Wort wie "Plan" passt dort nicht neben die Zahl.
FORECAST_ARROW = "→"

# Rueckfall fuer die Planungsfarbe ohne laufende App (Tests).
_FALLBACK_FORECAST = "cyan"


def forecast_color(widget: Widget) -> str:
    """Akzentfarbe des aktiven Themes für geplante Stunden.

    In ``render()`` gibt es keine CSS-Variablen, deshalb kommt die Farbe aus dem
    Theme-Objekt. Ohne App (Tests) fällt sie auf eine feste Farbe zurück.
    """
    try:
        return str(widget.app.current_theme.accent or _FALLBACK_FORECAST)
    except Exception:
        return _FALLBACK_FORECAST


class DayTile(Widget):
    """Einzelne Tages-Kachel im Kalender."""

    DEFAULT_CSS = """
    DayTile {
        width: 1fr;
        height: 100%;
        min-height: 6;
        padding: 0 1;
        border: solid $surface-lighten-2;
    }

    DayTile.weekend {
        background: $surface-darken-1;
    }

    DayTile.holiday {
        background: $surface-darken-1;
    }

    DayTile.gap {
        border: solid $error;
    }

    DayTile.today {
        border: solid $accent;
    }

    DayTile.outside {
        background: $surface-darken-2;
    }

    DayTile.forecast {
        border: dashed $accent;
    }
    """

    def __init__(
        self,
        day_date: date,
        day_data: TimesheetDay | None = None,
        holiday_name: str = "",
        is_gap: bool = False,
        is_outside: bool = False,
        hours_per_day: float = 8.0,
        jira_host: str = "",
        is_holiday: bool = False,
        forecast_hours: float = 0.0,
        categories: dict[str, BookingCategory] | None = None,
        booking_plan: tuple[BookingCategory, float] | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self._categories = dict(categories or {})
        # Zusatzplanung einer Buchungsart an diesem Tag (Art, tatsaechliche Zeit).
        self._booking_plan = booking_plan
        self._is_holiday = is_holiday
        self._forecast_hours = forecast_hours
        self._date = day_date
        self._day_data = day_data
        self._holiday_name = holiday_name
        self._is_gap = is_gap
        self._is_outside = is_outside
        self._hours_per_day = hours_per_day
        self._jira_host = jira_host

    def on_mount(self) -> None:
        """Setzt CSS-Klassen basierend auf dem Tag-Typ."""
        if self._is_outside:
            self.add_class("outside")
        elif self._date.weekday() >= 5:
            self.add_class("weekend")
        elif self._holiday_name:
            self.add_class("holiday")
        elif self._forecast_hours > 0 or self._booking_plan is not None:
            # Geplante Tage sind keine Luecke - der rote Rahmen wuerde hier taeuschen.
            self.add_class("forecast")
        elif self._is_gap:
            self.add_class("gap")

        if self._date == date.today():
            self.add_class("today")

    def render(self) -> Text:
        """Rendert den Inhalt der Kachel."""
        # overflow="fold": zu langer Text bricht innerhalb der Kachel um statt
        # abgeschnitten zu werden (z.B. "Christi Himmelfahrt").
        text = Text(overflow="fold")

        day_num = str(self._date.day)
        weekday = t(f"weekday.{self._date.weekday()}")

        if self._is_outside:
            text.append(f"{day_num} {weekday}", style="dim")
            return text

        if self._day_data and self._day_data.entries:
            # Nur normale Arbeit zaehlt gegen das Soll. Ein reiner
            # Bereitschaftstag zeigt keine Stundensumme, sonst stuende dort
            # eine gelbe 0 wie bei einer Luecke.
            total = self._day_data.work_hours
            # Am Wochenende und an Feiertagen ist das Soll 0 - jede Buchung ist Mehrarbeit.
            is_workday = self._date.weekday() < 5 and not self._is_holiday
            target = self._hours_per_day if is_workday else 0.0
            hour_style = "bold green" if total >= target else "bold yellow"

            text.append(f"{day_num} {weekday} ", style="bold")
            if self._day_data.has_work:
                text.append(f"{format_number(total)}h", style=hour_style)
            text.append("\n")

            for entry in self._day_data.entries:
                category = self._categories.get(entry.category)
                if category is not None:
                    # Tatsaechliche Zeit (8h Bereitschaft), nicht die gebuchten 2h.
                    line = f"{category.label} {compact_hours(category.actual_hours(entry.hours))}"
                    text.append(line[:20], style=f"bold {category_color(self, category)}")
                else:
                    ticket_line = f"{entry.ticket} {format_number(entry.hours)}h"
                    text.append(ticket_line[:20], style="dim")
                text.append("\n")

            self._append_forecast(text)

        elif self._holiday_name:
            text.append(f"{day_num} {weekday}", style="dim")
            text.append("\n")
            text.append(self._holiday_name, style="dim italic")

        elif self._date.weekday() >= 5:
            text.append(f"{day_num} {weekday}", style="dim")

        elif self._forecast_hours > 0:
            text.append(f"{day_num} {weekday}", style="bold")
            text.append("\n")
            self._append_forecast(text)

        elif self._is_gap:
            text.append(f"{day_num} {weekday} ", style="bold")
            text.append(f"{format_number(0.0, 1)}h", style="bold red")
            text.append("\n")
            text.append(t("calendar.no_entry"), style="red")

        else:
            text.append(f"{day_num} {weekday}", style="dim")

        self._append_booking_plan(text)
        return text

    def _append_booking_plan(self, text: Text) -> None:
        """Haengt die geplante Buchungsart an, auch an Wochenenden und Feiertagen."""
        if self._booking_plan is None:
            return
        category, hours = self._booking_plan
        line = t("forecast.booking_tile", label=category.label, hours=compact_hours(hours))
        text.append(f"\n{line}", style=f"italic {category_color(self, category)}")

    def _append_forecast(self, text: Text) -> None:
        """Hängt die geplanten Stunden in der Planungsfarbe an."""
        if self._forecast_hours <= 0:
            return
        label = t("forecast.tile", hours=format_number(self._forecast_hours))
        text.append(label, style=f"italic {forecast_color(self)}")

    @property
    def forecast_hours(self) -> float:
        """Geplante Stunden dieses Tages (0 ohne Planung)."""
        return self._forecast_hours


class WeekSummaryTile(Widget):
    """Wochensumme als letzte Kachel in einer Zeile."""

    DEFAULT_CSS = """
    WeekSummaryTile {
        width: 11;
        height: 100%;
        min-height: 6;
        padding: 0 1;
        border: solid $surface-lighten-2;
        background: $surface;
    }
    """

    def __init__(
        self,
        week_hours: float,
        hours_per_day: float = 8.0,
        week_number: int = 0,
        target_hours: float | None = None,
        forecast_hours: float = 0.0,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self._week_hours = week_hours
        # Offener Rest der Planung, also was zu den gebuchten Stunden noch dazukommt.
        self._forecast_hours = forecast_hours
        self._hours_per_day = hours_per_day
        self._week_number = week_number
        # Ohne Angabe gilt die volle Woche (Bestand vor dem Arbeitstage-Soll).
        self._target = hours_per_day * 5 if target_hours is None else target_hours

    def render(self) -> Text:
        """Rendert Kalenderwoche und Wochensumme."""
        text = Text()
        if self._week_number:
            text.append(f"{t('table.col.week')} {self._week_number}\n", style="dim")
        target = self._target
        # Mit Planung bezieht sich die Abweichung auf gebucht plus geplant.
        projected = self._week_hours + self._forecast_hours
        if self._week_hours == 0:
            text.append(f"{format_number(0.0)}h", style="dim")
        else:
            reached = self._week_hours >= target
            text.append(f"{format_number(self._week_hours)}h", style="bold green" if reached else "bold yellow")
        if self._forecast_hours > 0:
            text.append(f"\n{FORECAST_ARROW}{format_number(projected)}h", style=f"italic {forecast_color(self)}")
        # Abweichung gedaempft wie in der Qt-Fassung, in beide Richtungen.
        if projected > 0 and abs(projected - target) > 0.005:
            text.append(f"\n{format_delta(projected, target)}", style="dim")
        return text

    @property
    def target_hours(self) -> float:
        """Sollstunden dieser Woche (Arbeitstage im Monat mal Tagessoll)."""
        return self._target


class WeekRow(Horizontal):
    """Eine Wochenreihe mit 7 Tages-Kacheln + Wochensumme."""

    DEFAULT_CSS = """
    WeekRow {
        width: 100%;
        height: auto;
        min-height: 6;
        max-height: 12;
    }
    """


class CalendarView(VerticalScroll):
    """Monatskalender-Ansicht mit Wochen-Reihen und Tages-Kacheln."""

    DEFAULT_CSS = """
    CalendarView #cal-header {
        height: 1;
        width: 100%;
    }

    CalendarView .cal-header-cell {
        width: 1fr;
        height: 1;
        padding: 0 1;
        text-style: bold;
    }

    CalendarView .cal-header-sum {
        width: 11;
        height: 1;
        padding: 0 1;
        text-style: bold;
    }
    """

    def __init__(
        self,
        hours_per_day: float = 8.0,
        jira_host: str = "",
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self._hours_per_day = hours_per_day
        self._jira_host = jira_host
        self._forecast: dict[date, float] = {}
        self._categories: dict[str, BookingCategory] = {}
        self._booking_forecast: dict[date, tuple[BookingCategory, float]] = {}
        self._last_load: tuple[Timesheet, list[tuple[date, str]] | None, set[date] | None] | None = None

    def compose(self) -> ComposeResult:
        """Erzeugt den Header mit Wochentagnamen."""
        with Horizontal(id="cal-header"):
            for i in range(7):
                yield Static(t(f"weekday.{i}"), classes="cal-header-cell")
            yield Static(t("calendar.sum_header"), classes="cal-header-sum")

    def load_timesheet(
        self,
        timesheet: Timesheet,
        missing_days: list[tuple[date, str]] | None = None,
        holidays: set[date] | None = None,
    ) -> None:
        """Baut den Kalender aus Timesheet-Daten auf.

        Args:
            timesheet: Die Buchungen des Monats.
            missing_days: Feiertage und Luecken ohne Buchung (Datum, Grund).
            holidays: Alle Feiertage des Zeitraums, auch die mit Buchung. Sie
                zaehlen nicht ins Wochensoll.
        """
        self._last_load = (timesheet, missing_days, holidays)
        for widget in self.query("WeekRow"):
            widget.remove()

        day_map = {day.date: day for day in timesheet.days}
        gap_map = dict(missing_days or [])
        holiday_map = {d: reason for d, reason in (missing_days or []) if "\u2014" not in reason}
        holiday_dates = set(holidays or ()) | set(holiday_map)

        weeks = self._build_weeks(timesheet.date_from, timesheet.date_to)

        target_month = timesheet.date_from.month

        for week in weeks:
            row = WeekRow()
            self.mount(row)

            week_hours = 0.0
            week_forecast = 0.0
            # Soll nur fuer die Arbeitstage, die in diesem Monat liegen.
            week_target = sum(
                self._hours_per_day
                for d in week
                if d.month == target_month and d.weekday() < 5 and d not in holiday_dates
            )

            for d in week:
                is_outside = d.month != target_month
                day_data = day_map.get(d)
                holiday_name = holiday_map.get(d, "")
                is_gap = d in gap_map and "\u2014" in gap_map.get(d, "")

                if not is_outside and day_data:
                    week_hours += day_data.work_hours
                forecast_hours = 0.0 if is_outside else self._forecast.get(d, 0.0)
                # Die Kachel zeigt den Tagesplan, die Woche zaehlt nur den offenen Rest.
                booked_today = day_data.work_hours if day_data else 0.0
                week_forecast += open_rest(forecast_hours, booked_today)

                tile = DayTile(
                    day_date=d,
                    day_data=day_data if not is_outside else None,
                    holiday_name=holiday_name if not is_outside else "",
                    is_gap=is_gap and not is_outside,
                    is_outside=is_outside,
                    hours_per_day=self._hours_per_day,
                    jira_host=self._jira_host,
                    is_holiday=d in holiday_dates,
                    forecast_hours=forecast_hours,
                    categories=self._categories,
                    booking_plan=None if is_outside else self._booking_forecast.get(d),
                )
                row.mount(tile)

            row.mount(
                WeekSummaryTile(
                    week_hours=week_hours,
                    hours_per_day=self._hours_per_day,
                    week_number=week[0].isocalendar().week,
                    target_hours=week_target,
                    forecast_hours=week_forecast,
                )
            )

    def set_forecast(self, forecast: dict[date, float]) -> None:
        """Setzt die Planung (leer = keine) und zeichnet den Kalender neu.

        Die Planung bleibt beim nächsten ``load_timesheet`` erhalten, etwa nach
        dem Anonymisieren oder einem Monatswechsel.
        """
        self._forecast = dict(forecast)
        if self._last_load is not None:
            timesheet, missing_days, holidays = self._last_load
            self.load_timesheet(timesheet, missing_days=missing_days, holidays=holidays)

    def set_work_context(self, hours_per_day: float, jira_host: str) -> None:
        """Uebernimmt Soll je Tag und Jira-Adresse, sichtbar ab dem naechsten Laden."""
        self._hours_per_day = hours_per_day
        self._jira_host = jira_host.rstrip("/")

    def set_booking_forecast(self, plan: dict[date, tuple[BookingCategory, float]]) -> None:
        """Hinterlegt die Zusatzplanung einer Buchungsart, ohne neu zu zeichnen.

        Gezeichnet wird mit dem naechsten ``set_forecast`` bzw. ``load_timesheet``
        - die App ruft beides zusammen auf.
        """
        self._booking_forecast = dict(plan)

    def set_categories(self, categories: list[BookingCategory]) -> None:
        """Uebernimmt die Buchungsarten und zeichnet den Kalender neu."""
        by_key = {category.key: category for category in categories}
        if by_key == self._categories:
            return
        self._categories = by_key
        if self._last_load is not None:
            timesheet, missing_days, holidays = self._last_load
            self.load_timesheet(timesheet, missing_days=missing_days, holidays=holidays)

    @property
    def forecast(self) -> dict[date, float]:
        """Die aktuell angezeigte Planung."""
        return dict(self._forecast)

    def clear_calendar(self) -> None:
        """Leert den Kalender."""
        for widget in self.query("WeekRow"):
            widget.remove()

    @staticmethod
    def _build_weeks(date_from: date, date_to: date) -> list[list[date]]:
        """Baut Wochen-Listen auf (Mo-So), mit Padding-Tagen am Anfang/Ende."""
        first_day = date_from.replace(day=1)
        last_day = date_to

        start = first_day - timedelta(days=first_day.weekday())

        end = last_day + timedelta(days=6 - last_day.weekday()) if last_day.weekday() < 6 else last_day

        weeks: list[list[date]] = []
        current = start
        while current <= end:
            week: list[date] = []
            for _ in range(7):
                week.append(current)
                current += timedelta(days=1)
            weeks.append(week)

        return weeks
