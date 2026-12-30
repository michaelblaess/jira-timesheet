"""Dialog zum Anlegen und Bearbeiten manuell erfasster Zeiten."""

from __future__ import annotations

import contextlib
from dataclasses import dataclass
from datetime import date, timedelta

from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Input, Label, Select, Static
from textual_widgets import DatePickerScreen

from ticketprofiler_tui.i18n import t
from ticketprofiler_tui.models.booking_category import BookingCategory
from ticketprofiler_tui.services.duration import format_hours, parse_hours
from ticketprofiler_tui.services.manual_entry_service import ManualEntry

# Laengster Zeitraum, der sich auf einmal erfassen laesst.
MAX_RANGE_DAYS = 92


@dataclass
class ManualEntryResult:
    """Ergebnis des Dialogs: der Eintrag und was damit passieren soll."""

    entry: ManualEntry
    delete: bool = False
    # Letzter Tag, wenn die Zeit fuer mehrere Tage gelten soll.
    until: date | None = None


class ManualEntryScreen(ModalScreen[ManualEntryResult | None]):
    """Erfasst einen manuellen Zeiteintrag. Gibt None bei Abbruch zurueck."""

    DEFAULT_CSS = """
    ManualEntryScreen {
        align: center middle;
    }

    ManualEntryScreen > Vertical {
        width: 80;
        max-width: 90%;
        height: auto;
        max-height: 90%;
        background: $surface;
        border: thick $accent;
        padding: 1 2;
    }

    ManualEntryScreen #manual-title {
        text-align: center;
        text-style: bold;
        color: $accent;
        margin-bottom: 1;
    }

    ManualEntryScreen #manual-fields {
        height: auto;
        max-height: 70%;
    }

    ManualEntryScreen .manual-row {
        height: 3;
    }

    ManualEntryScreen .manual-row Label {
        width: 16;
        padding: 1 1;
    }

    ManualEntryScreen .manual-row Input,
    ManualEntryScreen .manual-row Select {
        width: 1fr;
    }

    ManualEntryScreen #manual-date-row Button {
        width: auto;
        margin-left: 1;
    }

    ManualEntryScreen #manual-error {
        color: $error;
        height: auto;
        padding: 0 1;
    }

    ManualEntryScreen #manual-buttons {
        dock: bottom;
        height: 3;
        align: center middle;
        margin-top: 1;
    }

    ManualEntryScreen #manual-buttons Button {
        margin: 0 1;
    }
    """

    BINDINGS = [
        Binding("escape", "cancel", "Esc"),
        Binding("ctrl+s", "save", "Ctrl+S"),
    ]

    def __init__(
        self,
        entry: ManualEntry | None = None,
        default_date: date | None = None,
        default_customer: str = "",
        customers: list[str] | None = None,
        categories: list[BookingCategory] | None = None,
    ) -> None:
        super().__init__()
        self._entry = entry
        # Ein Eintrag ohne Id ist eine Vorlage zum Duplizieren.
        self._is_edit = entry is not None and entry.entry_id > 0
        self._customers = list(customers or [])
        self._categories = list(categories or [])
        # Leer = normale Arbeit.
        self._category = entry.category if entry is not None else ""
        if entry is not None:
            self._date = entry.entry_date
            self._ticket = entry.ticket
            self._summary = entry.summary
            self._customer = entry.customer or default_customer
            self._hours_text = format_hours(entry.hours)
        else:
            self._date = default_date or date.today()
            self._ticket = ""
            self._summary = ""
            self._customer = default_customer
            self._hours_text = ""

    def compose(self) -> ComposeResult:
        """Baut Titel, Eingabefelder und Buttonleiste."""
        title = t("manual.title_edit") if self._is_edit else t("manual.title_new")
        with Vertical():
            yield Static(title, id="manual-title")
            with VerticalScroll(id="manual-fields"):
                with Horizontal(classes="manual-row", id="manual-date-row"):
                    yield Label(t("manual.date"))
                    yield Input(value=f"{self._date:%d.%m.%Y}", placeholder=t("manual.date_ph"), id="manual-date")
                    yield Button(t("manual.pick_date"), id="manual-pick-date")
                if not self._is_edit:
                    with Horizontal(classes="manual-row"):
                        yield Label(t("manual.until"))
                        yield Input(placeholder=t("manual.until_ph"), id="manual-until")
                with Horizontal(classes="manual-row"):
                    yield Label(t("manual.ticket"))
                    yield Input(value=self._ticket, id="manual-ticket")
                with Horizontal(classes="manual-row"):
                    yield Label(t("manual.summary"))
                    yield Input(value=self._summary, placeholder=t("manual.summary_ph"), id="manual-summary")
                with Horizontal(classes="manual-row"):
                    yield Label(t("manual.customer"))
                    yield Select(
                        options=[(name, name) for name in self._customer_options()],
                        # Select.NULL ist der Sentinel fuer "nichts gewaehlt".
                        # Select.BLANK gibt es nicht - es loest zu False auf und
                        # laesst den Dialog mit InvalidSelectValueError abstuerzen.
                        value=self._customer if self._customer else Select.NULL,
                        allow_blank=True,
                        id="manual-customer",
                    )
                with Horizontal(classes="manual-row"):
                    yield Label(t("manual.category"))
                    yield Select(
                        options=self._category_options(),
                        value=self._category,
                        allow_blank=False,
                        id="manual-category",
                    )
                with Horizontal(classes="manual-row"):
                    yield Label(t("manual.hours"))
                    yield Input(value=self._hours_text, placeholder=t("manual.hours_ph"), id="manual-hours")
            # Ausserhalb der scrollenden Felder, sonst sieht man die Meldung nicht.
            yield Static("", id="manual-error")
            with Horizontal(id="manual-buttons"):
                yield Button(t("common.btn_save"), variant="primary", id="manual-save")
                # Loeschen gibt es nur beim Bearbeiten - beim Anlegen waere es sinnlos.
                if self._is_edit:
                    yield Button(t("common.btn_delete"), variant="error", id="manual-delete")
                yield Button(t("common.btn_cancel"), variant="default", id="manual-cancel")

    def on_mount(self) -> None:
        """Setzt den Fokus auf das erste sinnvoll zu fuellende Feld."""
        target = "manual-ticket" if not self._is_edit else "manual-date"
        with contextlib.suppress(Exception):
            self.set_focus(self.query_one(f"#{target}", Input))

    # --- Aktionen ---------------------------------------------------

    @on(Button.Pressed, "#manual-save")
    def _on_save_pressed(self) -> None:
        """Speichern-Button."""
        self.action_save()

    @on(Button.Pressed, "#manual-cancel")
    def _on_cancel_pressed(self) -> None:
        """Abbrechen-Button."""
        self.action_cancel()

    @on(Button.Pressed, "#manual-delete")
    def _on_delete_pressed(self) -> None:
        """Loeschen-Button - die Rueckfrage stellt der Host."""
        if self._entry is None:
            return
        self.dismiss(ManualEntryResult(entry=self._entry, delete=True))

    @on(Button.Pressed, "#manual-pick-date")
    def _on_pick_date_pressed(self) -> None:
        """Oeffnet den Kalender zur Datumsauswahl."""
        current = self._read_date() or date.today()
        self.app.push_screen(
            DatePickerScreen(initial_date=current.isoformat()),
            callback=self._on_date_picked,
        )

    def _on_date_picked(self, selected: str | None) -> None:
        """Uebernimmt das im Kalender gewaehlte Datum."""
        if not selected:
            return
        with contextlib.suppress(ValueError):
            picked = date.fromisoformat(selected)
            self.query_one("#manual-date", Input).value = f"{picked:%d.%m.%Y}"

    def action_cancel(self) -> None:
        """Bricht ab, ohne zu speichern."""
        self.dismiss(None)

    def action_save(self) -> None:
        """Validiert die Eingaben und gibt den Eintrag zurueck."""
        entry_date = self._read_date()
        if entry_date is None:
            self._show_error(t("manual.err_date"))
            return

        until: date | None = None
        if not self._is_edit and self.query_one("#manual-until", Input).value.strip():
            until = self._read_date("manual-until")
            if until is None or not entry_date <= until <= entry_date + timedelta(days=MAX_RANGE_DAYS):
                self._show_error(t("manual.err_until", days=MAX_RANGE_DAYS))
                return

        hours = parse_hours(self.query_one("#manual-hours", Input).value)
        if hours is None or hours <= 0:
            self._show_error(t("manual.err_hours"))
            return

        ticket = self.query_one("#manual-ticket", Input).value.strip()
        summary = self.query_one("#manual-summary", Input).value.strip()
        if not ticket and not summary:
            self._show_error(t("manual.err_ticket_or_summary"))
            return

        self.dismiss(
            ManualEntryResult(
                entry=ManualEntry(
                    entry_id=self._entry.entry_id if self._entry is not None else 0,
                    entry_date=entry_date,
                    ticket=ticket,
                    summary=summary,
                    customer=self._selected_customer(),
                    hours=hours,
                    category=self._selected_category(),
                ),
                until=until,
            )
        )

    # --- Interna ----------------------------------------------------

    def _customer_options(self) -> list[str]:
        """Auswahlliste inklusive des aktuell gesetzten Kunden.

        Ein Eintrag, dessen Kunde inzwischen aus der Liste geflogen ist, darf
        seinen Wert beim Bearbeiten nicht stillschweigend verlieren.
        """
        options = list(self._customers)
        if self._customer and self._customer not in options:
            options.insert(0, self._customer)
        return options

    def _category_options(self) -> list[tuple[str, str]]:
        """Auswahl der Buchungsart: normale Arbeit plus alle Arten.

        Eine Art, die es nicht mehr gibt, bleibt beim Bearbeiten unter ihrem
        Schluessel stehen - sonst verloere der Eintrag seinen Wert unbemerkt.
        """
        options = [(t("manual.category_work"), "")]
        options += [(category.label, category.key) for category in self._categories]
        if self._category and all(key != self._category for _, key in options):
            options.append((self._category, self._category))
        return options

    def _selected_category(self) -> str:
        """Liest die gewaehlte Buchungsart, leer = normale Arbeit."""
        value = self.query_one("#manual-category", Select).value
        return str(value) if isinstance(value, str) else ""

    def _selected_customer(self) -> str:
        """Liest den gewaehlten Kunden; leere Auswahl ergibt einen leeren String."""
        value = self.query_one("#manual-customer", Select).value
        return str(value) if isinstance(value, str) else ""

    def _read_date(self, widget_id: str = "manual-date") -> date | None:
        """Liest das Datumsfeld. Akzeptiert TT.MM.JJJJ und ISO."""
        raw = self.query_one(f"#{widget_id}", Input).value.strip()
        if not raw:
            return None
        for parser in (self._parse_german_date, date.fromisoformat):
            try:
                return parser(raw)
            except ValueError:
                continue
        return None

    @staticmethod
    def _parse_german_date(raw: str) -> date:
        """Parst TT.MM.JJJJ. Wirft ValueError bei ungueltiger Eingabe."""
        parts = raw.split(".")
        if len(parts) != 3:
            raise ValueError(f"Kein deutsches Datum: {raw}")
        day, month, year = (int(p) for p in parts)
        return date(year, month, day)

    def _show_error(self, message: str) -> None:
        """Zeigt eine Fehlermeldung unter den Feldern an."""
        with contextlib.suppress(Exception):
            self.query_one("#manual-error", Static).update(message)
