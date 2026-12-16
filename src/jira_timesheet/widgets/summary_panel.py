"""Zusammenfassungs-Widget fuer den Stundenzettel."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from textual_widgets import StatusBar, StatusItem

from jira_timesheet.i18n import REDACTED_MONEY, format_eur, format_number, t
from jira_timesheet.models.booking_category import BookingCategory
from jira_timesheet.models.settings import DEFAULT_MANUAL_COLOR
from jira_timesheet.models.timesheet import Timesheet
from jira_timesheet.services.booking import summarize
from jira_timesheet.widgets.booking_style import category_color, compact_hours


def forecast_items(
    total_hours: float,
    hourly_rate: float,
    anonymized: bool,
    compact: bool = False,
    extra_amount: float = 0.0,
) -> list[StatusItem]:
    """Forecast-Stunden und, mit Stundensatz, der Forecast-Betrag netto.

    Args:
        total_hours: Gebucht plus offener Rest der Planung.
        hourly_rate: Stundensatz, 0 = kein Betrag.
        anonymized: Betrag zensieren (Screenshot-Modus).
        compact: Stunden und Betrag in einem Eintrag - für die volle Leiste der Jahresansicht.
        extra_amount: Betrag der Buchungsarten (Rufbereitschaft usw.), der zum Forecast dazukommt.

    Returns:
        Die Eintraege fuer die Statusleiste.
    """
    style = "bold italic"
    items = [StatusItem(t("summary.forecast"), f"{format_number(total_hours)}h", value_style=style)]
    if hourly_rate > 0:
        netto = total_hours * hourly_rate + extra_amount
        money = REDACTED_MONEY if anonymized else format_eur(netto)
        if compact:
            return [StatusItem(t("summary.forecast"), f"{format_number(total_hours)}h / {money}", value_style=style)]
        items.append(StatusItem(t("summary.forecast_net"), money, value_style=style))
    return items


class SummaryPanel(StatusBar):  # type: ignore[misc]
    """Einzeilige Kennzahlen: Soll/Ist/Differenz, Durchschnitt, Verdienst.

    Rahmen und Trenner kommen aus der StatusBar in textual-widgets - damit
    sieht die Leiste in allen Anwendungen gleich aus. Der InfoHeader taugt
    dafuer weiterhin nicht: sein Spaltenraster mit fester ``label_width``
    spreizt Label und Wert auseinander.
    """

    def __init__(self, hint: str = "", **kwargs: Any) -> None:
        # Der Hinweis kommt von der App, nicht aus dem Widget: er nennt eine
        # Taste, und welche das ist, weiss nur die aufgeloeste Belegung.
        super().__init__(hint=hint, **kwargs)
        self._timesheet: Timesheet | None = None
        self._target_hours: float = 0.0
        self._hourly_rate: float = 0.0
        self._vat_rate: float = 19.0
        # Anonymisierungs-Modus: zensiert Geldbetraege fuer Screenshots.
        self._anonymized: bool = False
        # Markierung des manuellen Anteils - gleiche Einstellung wie die Tabelle.
        self._mark_manual: bool = True
        self._manual_color: str = DEFAULT_MANUAL_COLOR
        # Planungsmodus: offener Rest im Monat, None = keine Planung aktiv.
        self._forecast_rest: float | None = None
        # Betrag der noch offenen Zusatzplanung (Rufbereitschaft) im Monat.
        self._forecast_booking_amount: float = 0.0
        # Buchungsarten mit eigenem Faktor, getrennt ausgewiesen.
        self._categories: list[BookingCategory] = []

    def set_forecast(self, rest_hours: float | None, booking_amount: float = 0.0) -> None:
        """Zeigt Forecast-Stunden und -Betrag (gebucht plus offener Rest) oder blendet sie aus.

        Args:
            rest_hours: Offener Rest der Planung im geladenen Monat, None ohne Planung.
            booking_amount: Betrag der noch offenen Zusatzplanung einer Buchungsart.
        """
        self._forecast_rest = rest_hours
        self._forecast_booking_amount = booking_amount
        self._aktualisieren()

    def on_mount(self) -> None:
        """Setzt den initialen Hinweistext."""
        self._aktualisieren()

    def update_timesheet(
        self,
        timesheet: Timesheet,
        target_hours: float = 0.0,
        hourly_rate: float = 0.0,
        vat_rate: float = 19.0,
        categories: Sequence[BookingCategory] = (),
    ) -> None:
        """Aktualisiert die Werte aus einem geladenen Timesheet."""
        self._timesheet = timesheet
        self._target_hours = target_hours
        self._hourly_rate = hourly_rate
        self._vat_rate = vat_rate
        self._categories = list(categories)
        # Frisch geladene (echte) Daten -> Geldbetraege wieder anzeigen.
        self._anonymized = False
        self._aktualisieren()

    def set_categories(self, categories: Sequence[BookingCategory]) -> None:
        """Hinterlegt die Buchungsarten, ohne neu zu zeichnen.

        Die Leiste gehoert der Ansicht, die gerade vorne steht - die App
        zeichnet danach ueber ``refresh_timesheet`` neu, wenn der Stundenzettel
        zu sehen ist.
        """
        self._categories = list(categories)

    def set_anonymized(self, value: bool) -> None:
        """Schaltet die Zensur der Geldbetraege ein/aus (Screenshot-Modus)."""
        self._anonymized = value
        self._aktualisieren()

    def show_items(self, items: list[StatusItem]) -> None:
        """Zeigt fremde Kennzahlen statt der Stundenzettel-Werte.

        Gedacht fuer die Ticket-Ansichten, die eigene Zahlen mitbringen. Der
        Stundenzettel bleibt gespeichert - ein Wechsel zurueck in die Liste
        stellt ihn ueber ``refresh_timesheet`` wieder her.

        Args:
            items:
                Die anzuzeigenden Eintraege. Leer zeigt den Hinweistext.
        """
        if not items:
            super().clear()
            return
        self.set_items(items)

    def refresh_timesheet(self) -> None:
        """Zeigt wieder die Kennzahlen des zuletzt geladenen Stundenzettels."""
        self._aktualisieren()

    def clear(self) -> None:
        """Setzt die Anzeige zurueck (zeigt den Generate-Hinweis)."""
        self._timesheet = None
        self._target_hours = 0.0
        self._hourly_rate = 0.0
        self._aktualisieren()

    def set_manual_marking(self, enabled: bool, color: str) -> None:
        """Uebernimmt die Markierungs-Einstellungen fuer den manuellen Anteil."""
        self._mark_manual = enabled
        self._manual_color = color
        self._aktualisieren()

    def _manual_style(self) -> str:
        """Rich-Style fuer den manuellen Stundenanteil."""
        return f"bold #{self._manual_color}" if self._mark_manual else "bold"

    def _aktualisieren(self) -> None:
        """Traegt die Kennzahlen in die Leiste ein.

        NICHT ``_redraw`` nennen — so heisst die interne Methode der
        StatusBar. Ein Override davon fuehrt in eine Endlosschleife, weil
        ``set_items``/``clear`` genau sie aufrufen. (``_render`` ist aus dem
        gleichen Grund tabu: das gehoert Textual selbst.)
        """
        if self._timesheet is None:
            # super(), nicht self: die eigene clear() setzt den Zustand
            # zurueck und ruft wieder hierher - das waere eine Endlosschleife.
            super().clear()
            return
        self.set_items(self._build_items())

    def _build_items(self) -> list[StatusItem]:
        """Stellt die Kennzahlen als Eintraege der Statusleiste zusammen."""
        assert self._timesheet is not None
        ts = self._timesheet
        # Soll/Ist, Durchschnitt und Differenz nur aus normaler Arbeit - die
        # Buchungsarten kommen aus einem anderen Topf und stehen daneben.
        split = summarize(ts.days, self._categories, self._hourly_rate)
        items = [
            StatusItem(t("summary.workdays"), str(ts.work_days)),
            StatusItem(t("summary.actual"), f"{format_number(ts.work_hours)}h"),
        ]

        # Manueller Anteil nur zeigen, wenn es welchen gibt - sonst bliebe eine
        # "0,00h"-Zelle stehen, die nichts aussagt.
        manual_hours = sum(e.hours for e in ts.all_entries if e.manual)
        if manual_hours > 0:
            items.append(
                StatusItem(
                    t("summary.manual"),
                    f"{format_number(manual_hours)}h",
                    value_style=self._manual_style(),
                )
            )

        if self._target_hours > 0:
            items.append(StatusItem(t("summary.target"), f"{format_number(self._target_hours)}h"))
            diff = ts.work_hours - self._target_hours
            sign = "+" if diff >= 0 else ""
            items.append(
                StatusItem(
                    "",
                    f"{sign}{format_number(diff)}h",
                    value_style="bold red" if diff < 0 else "bold green",
                )
            )

        # Ohne Beschriftung: das Zeichen selbst ist die Beschriftung.
        items.append(StatusItem("", f"Ø {format_number(ts.average_work_hours)}{t('summary.avg_suffix')}"))

        for total in split.totals:
            value = t(
                "booking.summary",
                days=total.days,
                actual=compact_hours(total.actual),
                billable=compact_hours(total.billable),
            )
            if self._hourly_rate > 0:
                value += f" · {REDACTED_MONEY if self._anonymized else format_eur(total.amount)}"
            items.append(
                StatusItem(
                    total.category.label,
                    value,
                    value_style=f"bold {category_color(self, total.category)}",
                )
            )

        if self._hourly_rate > 0:
            # Rechnungssumme ueber alle Toepfe: Arbeit plus Buchungsarten.
            netto = split.total_amount
            brutto = netto * (1.0 + self._vat_rate / 100.0)
            items.append(
                StatusItem(
                    t("summary.net"),
                    REDACTED_MONEY if self._anonymized else format_eur(netto),
                )
            )
            items.append(
                StatusItem(
                    t("summary.gross"),
                    REDACTED_MONEY if self._anonymized else format_eur(brutto),
                )
            )

        if self._forecast_rest is not None:
            items.extend(
                forecast_items(
                    ts.work_hours + self._forecast_rest,
                    self._hourly_rate,
                    self._anonymized,
                    extra_amount=split.special_amount + self._forecast_booking_amount,
                )
            )
        return items
