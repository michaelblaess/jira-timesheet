"""Settings-Dialog auf Basis von BaseSettingsScreen (textual-widgets)."""

from __future__ import annotations

import contextlib
from datetime import date
from pathlib import Path

from textual import on, work
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widget import Widget
from textual.widgets import Button, Checkbox, Input, Label, Select, Static, TabbedContent, TabPane
from textual_widgets import BaseSettingsScreen
from textual_widgets.keymap import KeymapStyle

from ticketprofiler_tui.i18n import t
from ticketprofiler_tui.models.booking_category import (
    BookingCategory,
    JiraHours,
    format_percent,
    normalize_ticket,
    parse_categories,
    parse_ticket_categories,
)
from ticketprofiler_tui.models.export_column import COLUMN_DEFAULTS, ExportColumn, default_label, parse_columns
from ticketprofiler_tui.models.settings import (
    DEFAULT_CUSTOMERS,
    DEFAULT_MANUAL_COLOR,
    Settings,
    normalize_color,
)
from ticketprofiler_tui.services.cache_service import CACHE_DIR
from ticketprofiler_tui.services.duration import parse_number
from ticketprofiler_tui.services.holiday_service import FEDERAL_STATES
from ticketprofiler_tui.services.jira_client import JiraClient, JiraClientError
from ticketprofiler_tui.services.manual_entry_service import DB_FILE
from ticketprofiler_tui.widgets.team_roster_panel import TeamRosterPanel

# Bundesland-Auswahl, alphabetisch nach Anzeigename sortiert.
_STATE_OPTIONS = [(f"{name} ({code})", code) for code, name in sorted(FEDERAL_STATES.items(), key=lambda x: x[1])]


def _keymap_style_options() -> list[tuple[str, str]]:
    """Baut die Auswahl der Belegungsstile.

    Als Funktion und nicht als Konstante, weil `t()` sonst beim Import
    ausgewertet wuerde und ein Sprachwechsel die Beschriftungen nicht mehr
    erreichte.

    Returns:
        Paare aus Beschriftung und gespeichertem Wert. Der leere Wert heisst
        "nach Betriebssystem" und ist die Vorgabe.
    """
    return [
        (t("settings.keymap_style_auto"), ""),
        (t("settings.keymap_style_classic"), KeymapStyle.CLASSIC.value),
        (t("settings.keymap_style_function_keys"), KeymapStyle.FUNCTION_KEYS.value),
    ]


def _jira_hours_options() -> list[tuple[str, str]]:
    """Auswahl, was die Jira-Stunden einer Buchungsart bedeuten."""
    return [
        (t("settings.booking_jira_billable"), JiraHours.BILLABLE.value),
        (t("settings.booking_jira_actual"), JiraHours.ACTUAL.value),
    ]


def parse_percent(text: str) -> float | None:
    """Liest eine Prozentangabe ("25", "25 %", "12,5") als Faktor.

    Returns:
        Faktor (0.25 fuer "25"), None bei leerer, ungueltiger oder nicht
        positiver Eingabe.
    """
    cleaned = text.replace("%", "").strip().replace(",", ".")
    if not cleaned:
        return None
    try:
        percent = float(cleaned)
    except ValueError:
        return None
    return percent / 100 if percent > 0 else None


def split_tickets(text: str) -> list[str]:
    """Zerlegt eine Ticketliste an Komma und Leerraum, normalisiert, ohne Dubletten."""
    tickets: list[str] = []
    for part in text.replace(",", " ").split():
        ticket = normalize_ticket(part)
        if ticket and ticket not in tickets:
            tickets.append(ticket)
    return tickets


def _category_key(label: str, taken: set[str]) -> str:
    """Bildet einen festen Schluessel fuer eine neue Buchungsart aus dem Namen."""
    base = "".join(ch if ch.isalnum() else "-" for ch in label.lower()).strip("-") or "art"
    key = base
    number = 2
    while key in taken:
        key = f"{base}-{number}"
        number += 1
    return key


# Zahlenfelder: Einstellung, Widget-Id, Wert bei leerem Feld (None = unveraendert).
_NUMBER_FIELDS: tuple[tuple[str, str, float | None], ...] = (
    ("hours_per_day", "set-hours-per-day", None),
    ("max_yearly_hours", "set-max-yearly", None),
    ("hourly_rate", "set-hourly-rate", 0.0),
    ("vat_rate", "set-vat-rate", 19.0),
)


class SettingsScreen(BaseSettingsScreen):
    """App-Settings-Dialog mit Tabs fuer Jira, Export und Berechnung.

    Erbt Look, Sprach-Tab und Save/Cancel-Leiste von BaseSettingsScreen.
    Arbeitet mit einem Settings-Dict; die App konvertiert von/zu der
    Settings-Dataclass.
    """

    DEFAULT_CSS = """
    SettingsScreen .settings-row Input,
    SettingsScreen .settings-row Select {
        width: 1fr;
    }

    SettingsScreen Checkbox {
        margin-bottom: 1;
    }

    SettingsScreen .hint {
        color: $text-muted;
        padding: 1 1;
        margin-top: 1;
        border: round $surface-lighten-2;
    }

    SettingsScreen .label-with-icon {
        width: 26;
        height: 1;
    }

    SettingsScreen .label-with-icon Label {
        width: auto;
        padding: 0 1 0 1;
    }

    SettingsScreen .info-icon {
        width: auto;
        height: 1;
        color: cyan;
        text-style: bold;
        padding: 0 1 0 0;
    }

    SettingsScreen .info-icon:hover {
        color: white;
        background: cyan 30%;
    }

    /* 9 Zellen sind das Minimum, in dem Textual "|X|" ungekuerzt rendert -
       darunter kuerzt es auf "…" (empirisch gemessen). */
    SettingsScreen .column-row Checkbox {
        width: 9;
        margin-bottom: 0;
    }

    SettingsScreen .column-row Input {
        width: 1fr;
    }

    SettingsScreen .column-head {
        height: 1;
        margin-top: 1;
    }

    SettingsScreen .column-head-cell {
        width: 9;
        color: $text-muted;
        text-style: bold;
    }

    SettingsScreen .cat-block {
        height: auto;
        margin-top: 1;
        padding: 0 1;
        border: round $surface-lighten-2;
    }

    SettingsScreen #btn-add-category {
        margin-top: 1;
    }

    SettingsScreen #budget-row Input {
        width: 1fr;
    }

    SettingsScreen #budget-row Button {
        width: auto;
        margin-left: 1;
        margin-right: 2;
    }

    /* Die Seite muss auf ein 30-Zeilen-Terminal passen. Jede Zeile, die
       hier zugegeben wird, schiebt die Merkliste aus dem Bild - genau das
       ist am 10.08.2026 passiert. Deshalb ueberall margin 0. */
    SettingsScreen .team-intro {
        color: $text-muted;
        height: auto;
    }

    SettingsScreen .team-row {
        height: auto;
    }

    SettingsScreen .team-row Button {
        width: auto;
        margin-left: 1;
    }

    SettingsScreen .team-row Label {
        width: auto;
        padding: 1 1 0 0;
    }

    /* Ohne feste Breite quetschen Eingabefeld und Knopf daneben das
       Auswahlfeld auf eine einzige Spalte zusammen - gemessen: Breite 1. */
    SettingsScreen #team-target {
        width: 26;
    }

    SettingsScreen #team-name {
        width: 1fr;
    }

    SettingsScreen .team-state {
        color: $text-muted;
        height: 1;
    }

    /* Feste Hoehen: ohne sie waechst die Trefferliste bei jeder Suche und
       schiebt alles darunter weg. Die Merkliste darf kleiner sein, sie ist
       Kontrolle und kein Arbeitsbereich. */
    /* Sieben Zeilen: Kopfzeile plus sechs Treffer. Acht waeren eine zu
       viel - dann rutscht die Entfernen-Zeile aus dem Bild. Gemessen. */
    SettingsScreen #team-hits {
        height: 7;
    }

    SettingsScreen #team-remove-target {
        width: 30;
    }
    """

    def app_tabs(self) -> ComposeResult:
        """Erstellt die app-spezifischen Tabs."""
        with TabPane(t("settings.tab_jira"), id="settings-tab-jira"), VerticalScroll():
            yield from self._text_row(
                "settings.host",
                "set-host",
                "jira_host",
                "https://jira.example.com",
                tooltip_key="settings.host_tip",
            )
            yield from self._text_row(
                "settings.token",
                "set-token",
                "jira_token",
                "Token",
                password=True,
                tooltip_key="settings.token_tip",
            )
            yield from self._text_row(
                "settings.email",
                "set-email",
                "email",
                "user@example.com",
                tooltip_key="settings.email_tip",
            )
            keyring_box = Checkbox(
                t("settings.use_keyring"), value=bool(self._settings.get("use_keyring", True)), id="set-use-keyring"
            )
            keyring_box.tooltip = t("settings.use_keyring_tip")
            keyring_box.disabled = not Settings.secret_store().available
            yield keyring_box
            legacy_on = bool(self._settings.get("use_legacy_api", False))
            budget_raw = self._settings.get("budget_field", "")
            budget_value = "" if budget_raw is None else str(budget_raw)
            with Horizontal(classes="settings-row", id="budget-row"):
                yield from self._label_with_icon(t("settings.budget_field"), t("settings.budget_field_tip"))
                yield Input(value=budget_value, placeholder="customfield_12345", id="set-budget-field")
                detect_btn = Button(
                    t("settings.budget_detect"),
                    id="btn-detect-budget",
                    disabled=legacy_on,
                )
                detect_btn.tooltip = t("settings.budget_detect_tip")
                yield detect_btn
            with Horizontal(classes="settings-row"):
                yield from self._label_with_icon(t("settings.use_legacy_api_label"), t("settings.use_legacy_api_hint"))
                yield Checkbox(
                    t("settings.use_legacy_api"),
                    value=legacy_on,
                    id="set-use-legacy-api",
                )

        with TabPane(t("settings.tab_network"), id="settings-tab-network"), VerticalScroll():
            yield Static(t("settings.tls_section"), classes="hint")
            pruefen = Checkbox(
                t("settings.verify_ssl"),
                value=bool(self._settings.get("verify_ssl", True)),
                id="set-verify-ssl",
            )
            pruefen.tooltip = t("settings.verify_ssl_tip")
            yield pruefen
            yield from self._text_row(
                "settings.ca_bundle",
                "set-ca-bundle",
                "ca_bundle",
                "",
                tooltip_key="settings.ca_bundle_tip",
            )
            yield from self._text_row("settings.client_cert", "set-client-cert", "client_cert", "")
            yield from self._text_row("settings.client_key", "set-client-key", "client_key", "")
            yield from self._text_row(
                "settings.client_key_password",
                "set-client-key-password",
                "client_key_password",
                "",
                password=True,
            )
            yield from self._text_row(
                "settings.proxy_url",
                "set-proxy-url",
                "proxy_url",
                "http://proxy.example.com:8080",
                tooltip_key="settings.proxy_url_tip",
            )
            yield Static(t("settings.proxy_hint"), classes="hint")

        with TabPane(t("settings.tab_export"), id="settings-tab-export"), VerticalScroll():
            yield from self._text_row("settings.logo", "set-logo", "logo_path", "")
            with Horizontal(classes="settings-row"):
                yield Label(t("settings.export_language"))
                yield Select[str](
                    [(t("settings.export_language_ui"), ""), ("Deutsch", "de"), ("English", "en")],
                    value=str(self._settings.get("export_language", "") or ""),
                    allow_blank=False,
                    id="set-export-language",
                )
            yield Checkbox(
                t("settings.target_export"),
                value=bool(self._settings.get("show_target_hours_in_export", False)),
                id="set-target-export",
            )
            yield Checkbox(
                t("settings.ticket_links_export"),
                value=bool(self._settings.get("show_ticket_links_in_export", False)),
                id="set-ticket-links-export",
            )
            yield from self._text_row(
                "settings.default_customer",
                "set-default-customer",
                "default_customer",
                "Vertrieb",
                tooltip_key="settings.default_customer_tip",
            )
            with Horizontal(classes="settings-row"):
                yield from self._label_with_icon(t("settings.customers"), t("settings.customers_tip"))
                yield Input(
                    value=", ".join(self._customer_list()),
                    placeholder="Vertrieb, Corporate",
                    id="set-customers",
                )
            yield Checkbox(
                t("settings.mark_manual"),
                value=bool(self._settings.get("mark_manual_entries", True)),
                id="set-mark-manual",
            )
            yield from self._text_row(
                "settings.manual_color",
                "set-manual-color",
                "manual_entry_color",
                DEFAULT_MANUAL_COLOR,
                tooltip_key="settings.manual_color_tip",
            )
            yield Static(t("settings.manual_color_hint"), classes="hint")

        with TabPane(t("settings.tab_columns"), id="settings-tab-columns"), VerticalScroll():
            yield Static(t("settings.columns_hint"), classes="hint")
            with Horizontal(classes="column-row column-head"):
                yield Static(t("settings.col_visible"), classes="column-head-cell")
                yield Static(t("settings.col_export"), classes="column-head-cell")
                yield Static(t("settings.col_label"))
            for index, column in enumerate(parse_columns(self._settings.get("export_columns"))):
                with Horizontal(classes="settings-row column-row"):
                    yield Checkbox("", value=column.visible, id=f"set-col-visible-{index}")
                    yield Checkbox("", value=column.enabled, id=f"set-col-enabled-{index}")
                    yield Input(
                        value=column.label,
                        placeholder=default_label(column.key),
                        id=f"set-col-label-{index}",
                    )

        with TabPane(t("settings.tab_booking"), id="settings-tab-booking"), VerticalScroll():
            yield Static(t("settings.booking_hint"), classes="hint")
            tickets = self._tickets_by_category()
            # Schluessel je Block, in Reihenfolge der Ids; None = neu angelegt.
            self._category_keys: list[str | None] = []
            for category in parse_categories(self._settings.get("booking_categories")):
                yield self._category_block(len(self._category_keys), category, tickets.get(category.key, []))
                self._category_keys.append(category.key)
            yield Button(t("settings.booking_add"), id="btn-add-category")

        with TabPane(t("settings.tab_calc"), id="settings-tab-calc"), VerticalScroll():
            with Horizontal(classes="settings-row"):
                yield Label(t("settings.federal_state"))
                yield Select(
                    options=_STATE_OPTIONS,
                    value=str(self._settings.get("federal_state", "SN")),
                    allow_blank=False,
                    id="set-federal-state",
                )
            yield from self._text_row("settings.hours_per_day", "set-hours-per-day", "hours_per_day", "8.0")
            yield from self._text_row("settings.max_yearly", "set-max-yearly", "max_yearly_hours", "1720.0")
            yield from self._text_row(
                "settings.hourly_rate",
                "set-hourly-rate",
                "hourly_rate",
                "0",
                tooltip_key="settings.hourly_rate_tip",
            )
            yield from self._text_row(
                "settings.vat_rate",
                "set-vat-rate",
                "vat_rate",
                "19",
                tooltip_key="settings.vat_rate_tip",
            )
            year_value = self._settings.get("year", 0)
            year_str = str(year_value) if isinstance(year_value, int) and year_value > 0 else ""
            with Horizontal(classes="settings-row"):
                yield Label(t("settings.year"))
                yield Input(value=year_str, placeholder=str(date.today().year), id="set-year")
            yield from self._text_row("settings.vacation_days", "set-vacation-days", "vacation_days", "30")

        with TabPane(t("settings.tab_tickets"), id="settings-tab-tickets"), VerticalScroll():
            # Ohne diesen Satz versteht die Seite niemand: die Felder heissen
            # nach Gruppen, nicht nach dem, was sie bewirken.
            yield Static(t("settings.board_intro"), classes="hint")
            for label, widget_id, settings_key in (
                ("active", "set-board-active", "board_active_status"),
                ("backlog", "set-board-backlog", "board_backlog_status"),
                ("acceptance", "set-board-acceptance", "board_acceptance_status"),
                ("handback", "set-board-handback", "board_handback_status"),
                ("closing", "set-board-closing", "board_closing_status"),
                ("done", "set-board-done", "board_done_status"),
                ("priorities", "set-board-priorities", "board_priorities"),
            ):
                yield from self._list_row(
                    f"settings.board_{label}",
                    widget_id,
                    settings_key,
                    f"settings.board_{label}_ph",
                    f"settings.board_{label}_tip",
                )
            yield from self._text_row(
                "settings.board_window_days",
                "set-board-window-days",
                "board_window_days",
                "90",
                tooltip_key="settings.board_window_days_tip",
            )
            yield from self._text_row(
                "settings.board_stale_days",
                "set-board-stale-days",
                "board_stale_days",
                "180",
                tooltip_key="settings.board_stale_days_tip",
            )
            for label, widget_id, settings_key, default in (
                ("active", "set-board-threshold-active", "board_threshold_active", "20"),
                (
                    "acceptance",
                    "set-board-threshold-acceptance",
                    "board_threshold_acceptance",
                    "10",
                ),
                ("closing", "set-board-threshold-closing", "board_threshold_closing", "0"),
            ):
                yield from self._text_row(
                    f"settings.board_threshold_{label}",
                    widget_id,
                    settings_key,
                    default,
                    tooltip_key="settings.board_threshold_tip",
                )

        with TabPane(t("settings.tab_team"), id="settings-tab-team"), VerticalScroll():
            stored = self._settings.get("team_members") or []
            yield TeamRosterPanel(
                stored if isinstance(stored, list) else [],
                self._current_credentials,
            )
            yield Checkbox(
                t("settings.start_new_tickets"),
                value=bool(self._settings.get("start_with_new_tickets", False)),
                id="set-start-new-tickets",
            )

        with TabPane(t("settings.tab_keyboard"), id="settings-tab-keyboard"), VerticalScroll():
            yield Static(t("settings.keymap_intro"), classes="hint")
            with Horizontal(classes="settings-row"):
                yield Label(t("settings.keymap_style"))
                yield Select(
                    options=_keymap_style_options(),
                    value=str(self._settings.get("keymap_style", "") or ""),
                    allow_blank=False,
                    id="set-keymap-style",
                )
            checkbox = Checkbox(
                t("settings.keymap_vim"),
                value=bool(self._settings.get("keymap_vim", False)),
                id="set-keymap-vim",
            )
            checkbox.tooltip = t("settings.keymap_vim_tip")
            yield checkbox
            yield Static(t("settings.keymap_custom_hint"), classes="hint")

    @on(Checkbox.Changed, "#set-use-legacy-api")
    def _on_legacy_changed(self, event: Checkbox.Changed) -> None:
        """Deaktiviert die Budget-Autoerkennung im Legacy-Modus."""
        self.query_one("#btn-detect-budget", Button).disabled = event.value

    @on(Button.Pressed, "#btn-detect-budget")
    def _on_detect_budget_pressed(self) -> None:
        """Startet die Budget-Feld-Autoerkennung (Cloud-Modus)."""
        self._detect_budget_field()

    @work(exclusive=True)
    async def _detect_budget_field(self) -> None:
        """Ermittelt das Budget-Custom-Field ueber /rest/api/3/field.

        Liest Host/Mail/Token aus den aktuellen Eingabefeldern (damit auch
        frisch eingetippte Werte greifen), sucht Custom-Fields mit "budget"
        im Namen und traegt den Treffer ins Budget-Feld ein.
        """
        host = self.query_one("#set-host", Input).value.strip()
        email = self.query_one("#set-email", Input).value.strip()
        token = self.query_one("#set-token", Input).value.strip()
        proxy = self.query_one("#set-proxy-url", Input).value.strip()

        if not host or not email or not token:
            self.notify(t("settings.budget_detect_need_creds"), severity="warning")
            return

        self.notify(t("settings.budget_detect_running"))
        client = JiraClient(
            host=host,
            email=email,
            token=token,
            legacy=False,
            proxy=proxy,
            tls=getattr(self.app, "tls_settings", None),
        )

        try:
            matches = await client.detect_budget_field("budget")
        except JiraClientError as exc:
            self.notify(str(exc), severity="error")
            return
        except Exception as exc:  # noqa: BLE001 - jede Netzwerk-/Parse-Panne als Toast
            self.notify(str(exc), severity="error")
            return

        if not matches:
            self.notify(t("settings.budget_detect_none"), severity="warning")
            return

        field_id, field_name = matches[0]
        self.query_one("#set-budget-field", Input).value = field_id

        if len(matches) == 1:
            self.notify(t("settings.budget_detect_found", name=field_name, field=field_id))
        else:
            listing = ", ".join(f"{name} ({fid})" for fid, name in matches)
            self.notify(t("settings.budget_detect_multi", listing=listing), severity="warning")

    def _text_row(
        self,
        label_key: str,
        widget_id: str,
        settings_key: str,
        placeholder: str,
        password: bool = False,
        tooltip_key: str = "",
    ) -> ComposeResult:
        """Baut eine Label/Input-Zeile fuer ein Settings-Feld.

        Args:
            label_key:
                i18n-Key des Labels.
            widget_id:
                DOM-Id des Inputs.
            settings_key:
                Schluessel im Settings-Dict fuer den Vorgabewert.
            placeholder:
                Platzhaltertext.
            password:
                True maskiert die Eingabe.
            tooltip_key:
                Optionaler i18n-Key fuer einen Hover-Tooltip am Input.
        """
        raw = self._settings.get(settings_key, "")
        value = "" if raw is None else str(raw)
        with Horizontal(classes="settings-row"):
            if tooltip_key:
                yield from self._label_with_icon(t(label_key), t(tooltip_key))
            else:
                yield Label(t(label_key))
            yield Input(value=value, placeholder=placeholder, password=password, id=widget_id)

    def _list_row(
        self,
        label_key: str,
        widget_id: str,
        settings_key: str,
        placeholder_key: str,
        tooltip_key: str,
    ) -> ComposeResult:
        """Baut eine Zeile fuer eine kommagetrennte Liste.

        Die Platzhalter sind bewusst erfundene Statusnamen: sie zeigen die
        Schreibweise, ohne die Namen einer fremden Jira-Instanz zu verraten.

        Args:
            label_key:
                i18n-Key der Beschriftung.
            widget_id:
                DOM-Id des Eingabefelds.
            settings_key:
                Schluessel im Settings-Dict, erwartet eine Liste.
            placeholder_key:
                i18n-Key des Platzhalters.
            tooltip_key:
                i18n-Key der Erklaerung am (?)-Symbol.
        """
        raw = self._settings.get(settings_key)
        values = [str(item).strip() for item in raw if str(item).strip()] if isinstance(raw, list) else []
        with Horizontal(classes="settings-row"):
            yield from self._label_with_icon(t(label_key), t(tooltip_key))
            yield Input(value=", ".join(values), placeholder=t(placeholder_key), id=widget_id)

    def _label_with_icon(self, label_text: str, tip: str) -> ComposeResult:
        """Erzeugt Label + (?)-Hover-Tooltip-Icon in der Label-Spalte.

        Einheitliches Tooltip-Muster (analog console-error-scanner): ein
        ASCII-(?) neben dem Label, das beim Hover den Erklaerungstext zeigt.

        Args:
            label_text:
                Der Label-Text.
            tip:
                Der Tooltip-Text fuer das (?)-Icon.
        """
        with Horizontal(classes="label-with-icon"):
            yield Label(label_text)
            icon = Static(t("settings.info_icon"), classes="info-icon")
            icon.tooltip = tip
            yield icon

    def _icon_label(self, label_text: str, tip: str) -> Horizontal:
        """Wie ``_label_with_icon``, aber als fertiges Widget zum Mounten."""
        icon = Static(t("settings.info_icon"), classes="info-icon")
        icon.tooltip = tip
        return Horizontal(Label(label_text), icon, classes="label-with-icon")

    def _tickets_by_category(self) -> dict[str, list[str]]:
        """Zugeordnete Tickets je Buchungsart aus dem Settings-Dict."""
        result: dict[str, list[str]] = {}
        for ticket, key in parse_ticket_categories(self._settings.get("ticket_categories")).items():
            result.setdefault(key, []).append(ticket)
        return result

    def _category_block(self, index: int, category: BookingCategory | None, tickets: list[str]) -> Vertical:
        """Baut den Block einer Buchungsart (Name, Faktor, Jira-Stunden, Tickets).

        Args:
            index: Laufende Nummer fuer die Widget-Ids.
            category: Bestehende Art oder None fuer einen leeren Block.
            tickets: Zugeordnete Tickets.

        Returns:
            Der Block als Widget, fuer compose und fuer mount gleichermassen.
        """
        mode = category.jira_hours.value if category is not None else JiraHours.ACTUAL.value
        return Vertical(
            Horizontal(
                self._icon_label(t("settings.booking_label"), t("settings.booking_label_tip")),
                Input(value=category.label if category is not None else "", id=f"set-cat-label-{index}"),
                classes="settings-row",
            ),
            Horizontal(
                self._icon_label(t("settings.booking_factor"), t("settings.booking_factor_tip")),
                Input(
                    value=format_percent(category.factor) if category is not None else "",
                    placeholder="25",
                    id=f"set-cat-factor-{index}",
                ),
                classes="settings-row",
            ),
            Horizontal(
                self._icon_label(t("settings.booking_jira"), t("settings.booking_jira_tip")),
                Select(_jira_hours_options(), value=mode, allow_blank=False, id=f"set-cat-jira-{index}"),
                classes="settings-row",
            ),
            Horizontal(
                self._icon_label(t("settings.booking_tickets"), t("settings.booking_tickets_tip")),
                Input(value=", ".join(tickets), placeholder="ABC-123, ABC-456", id=f"set-cat-tickets-{index}"),
                classes="settings-row",
            ),
            classes="cat-block",
        )

    @on(Button.Pressed, "#btn-add-category")
    async def _on_add_category(self) -> None:
        """Haengt einen leeren Block fuer eine neue Buchungsart an."""
        button = self.query_one("#btn-add-category", Button)
        if not isinstance(button.parent, Widget):
            return
        index = len(self._category_keys)
        self._category_keys.append(None)
        block = self._category_block(index, None, [])
        # Erst nach dem Einhaengen gibt es das Namensfeld - ohne await fand
        # query_one es nicht, und der Fehler landete im Absturzdialog.
        await button.parent.mount(block, before=button)
        block.scroll_visible()
        self.set_focus(self.query_one(f"#set-cat-label-{index}", Input))

    def _collect_booking(self, settings: dict[str, object]) -> None:
        """Liest Buchungsarten und Ticket-Zuordnung aus den Bloecken.

        Ein Block ohne Namen gilt als entfernt. Ein Block mit ungueltigem
        Faktor wird ebenfalls verworfen - eine Art ohne Faktor koennte nichts
        rechnen. Steht ein Ticket in mehreren Bloecken, gilt der letzte.
        """
        categories: list[dict[str, object]] = []
        assignment: dict[str, str] = {}
        taken = {key for key in self._category_keys if key}
        # Felder ohne eigenes Eingabefeld (Kennfarbe) aus dem gespeicherten Stand uebernehmen.
        stored = {c.key: c for c in parse_categories(self._settings.get("booking_categories"))}
        for index, stored_key in enumerate(self._category_keys):
            label = self.query_one(f"#set-cat-label-{index}", Input).value.strip()
            factor = parse_percent(self.query_one(f"#set-cat-factor-{index}", Input).value)
            if not label or factor is None:
                continue
            key = stored_key or _category_key(label, taken)
            taken.add(key)
            mode = self.query_one(f"#set-cat-jira-{index}", Select).value
            categories.append(
                BookingCategory(
                    key=key,
                    label=label,
                    factor=factor,
                    jira_hours=JiraHours(mode) if isinstance(mode, str) else JiraHours.ACTUAL,
                    color=stored[key].color if key in stored else "",
                ).to_dict()
            )
            for ticket in split_tickets(self.query_one(f"#set-cat-tickets-{index}", Input).value):
                assignment[ticket] = key
        settings["booking_categories"] = categories
        settings["ticket_categories"] = assignment

    def storage_paths(self) -> list[tuple[str, Path]]:
        """Speicherort-Tab: settings.json, Worklog-Cache, manuelle Zeiten, Zustimmung."""
        paths: list[tuple[str, Path]] = [
            (t("settings.storage.config"), Settings.SETTINGS_FILE),
            (t("settings.storage.cache"), CACHE_DIR),
            (t("settings.storage.manual_db"), DB_FILE),
            (t("settings.storage.disclaimer"), Settings.SETTINGS_DIR / "disclaimer.json"),
        ]
        # Die beiden Fehlerprotokolle nur auffuehren, wenn es sie gibt - sonst
        # schickt der Tab den Anwender zu Dateien, die nie angelegt wurden.
        for key, name in (
            ("settings.storage.crash", "last-crash.txt"),
            ("settings.storage.fault", "fault.log"),
        ):
            datei = Settings.SETTINGS_DIR / name
            if datei.is_file():
                paths.append((t(key), datei))
        return paths

    def action_save(self) -> None:
        """Speichert erst, wenn alle Zahlenfelder lesbar sind."""
        for _, widget_id, _ in _NUMBER_FIELDS:
            field = self.query_one(f"#{widget_id}", Input)
            if field.value.strip() and parse_number(field.value) is None:
                self.app.notify(t("settings.bad_number", value=field.value), severity="error")
                for pane in field.ancestors_with_self:
                    if isinstance(pane, TabPane) and pane.id:
                        self.query_one(TabbedContent).active = pane.id
                field.focus()
                return
        super().action_save()

    def collect_app_settings(self, settings: dict[str, object]) -> None:
        """Liest die Widget-Werte ins Ergebnis-Dict."""
        settings["jira_host"] = self.query_one("#set-host", Input).value.strip()
        settings["jira_token"] = self.query_one("#set-token", Input).value.strip()
        settings["email"] = self.query_one("#set-email", Input).value.strip()
        settings["budget_field"] = self.query_one("#set-budget-field", Input).value.strip()
        settings["use_legacy_api"] = self.query_one("#set-use-legacy-api", Checkbox).value
        settings["proxy_url"] = self.query_one("#set-proxy-url", Input).value.strip()
        settings["logo_path"] = self.query_one("#set-logo", Input).value.strip()

        settings["use_keyring"] = self.query_one("#set-use-keyring", Checkbox).value
        settings["export_language"] = str(self.query_one("#set-export-language", Select).value)
        settings["show_target_hours_in_export"] = self.query_one("#set-target-export", Checkbox).value
        settings["show_ticket_links_in_export"] = self.query_one("#set-ticket-links-export", Checkbox).value
        settings["default_customer"] = self.query_one("#set-default-customer", Input).value.strip()
        settings["customers"] = self._collect_customers()
        settings["mark_manual_entries"] = self.query_one("#set-mark-manual", Checkbox).value
        settings["manual_entry_color"] = normalize_color(self.query_one("#set-manual-color", Input).value)
        settings["export_columns"] = self._collect_columns()
        self._collect_booking(settings)

        state_value = self.query_one("#set-federal-state", Select).value
        if isinstance(state_value, str):
            settings["federal_state"] = state_value

        style_value = self.query_one("#set-keymap-style", Select).value
        if isinstance(style_value, str):
            settings["keymap_style"] = style_value
        settings["keymap_vim"] = self.query_one("#set-keymap-vim", Checkbox).value

        settings["verify_ssl"] = self.query_one("#set-verify-ssl", Checkbox).value
        settings["ca_bundle"] = self.query_one("#set-ca-bundle", Input).value.strip()
        settings["client_cert"] = self.query_one("#set-client-cert", Input).value.strip()
        settings["client_key"] = self.query_one("#set-client-key", Input).value.strip()
        settings["client_key_password"] = self.query_one("#set-client-key-password", Input).value

        # Ungueltiges hat action_save schon abgelehnt, None heisst hier: leer.
        for key, widget_id, empty in _NUMBER_FIELDS:
            number = parse_number(self.query_one(f"#{widget_id}", Input).value)
            if number is not None:
                settings[key] = number
            elif empty is not None:
                settings[key] = empty

        year_str = self.query_one("#set-year", Input).value.strip()
        settings["year"] = int(year_str) if year_str.isdigit() else 0

        with contextlib.suppress(ValueError):
            settings["vacation_days"] = int(self.query_one("#set-vacation-days", Input).value.strip())

        self._collect_board_settings(settings)
        settings["team_members"] = self.query_one(TeamRosterPanel).storage()
        settings["start_with_new_tickets"] = self.query_one("#set-start-new-tickets", Checkbox).value

    def _current_credentials(self) -> tuple[str, str, str, str]:
        """Liefert Host, Mailadresse, Token und Proxy aus den Eingabefeldern.

        Bewusst aus den Feldern und nicht aus den gespeicherten Werten: wer
        die Zugangsdaten gerade erst eingetippt hat, soll sofort suchen
        koennen, ohne vorher zu speichern.

        Returns:
            Die vier Werte in dieser Reihenfolge, jeweils ohne Leerraum.
        """
        return (
            self.query_one("#set-host", Input).value.strip(),
            self.query_one("#set-email", Input).value.strip(),
            self.query_one("#set-token", Input).value.strip(),
            self.query_one("#set-proxy-url", Input).value.strip(),
        )

    def _collect_board_settings(self, settings: dict[str, object]) -> None:
        """Liest die Seite "Tickets" ins Ergebnis-Dict.

        Eine leere Liste ist hier eine gueltige Angabe und kein fehlender
        Wert: ohne Zuordnung ordnet der Kern nach der Jira-Statuskategorie
        zu. Deshalb faellt nichts auf eine Vorgabe zurueck.
        """
        for key, widget_id in (
            ("board_active_status", "set-board-active"),
            ("board_backlog_status", "set-board-backlog"),
            ("board_acceptance_status", "set-board-acceptance"),
            ("board_handback_status", "set-board-handback"),
            ("board_closing_status", "set-board-closing"),
            ("board_done_status", "set-board-done"),
            ("board_priorities", "set-board-priorities"),
        ):
            settings[key] = self._split_list(widget_id)

        for key, widget_id, tage in (
            ("board_window_days", "set-board-window-days", 90),
            ("board_stale_days", "set-board-stale-days", 180),
        ):
            raw = self.query_one(f"#{widget_id}", Input).value.strip()
            settings[key] = int(raw) if raw.isdigit() else tage

        for key, widget_id, arbeitstage in (
            ("board_threshold_active", "set-board-threshold-active", 20.0),
            ("board_threshold_acceptance", "set-board-threshold-acceptance", 10.0),
            ("board_threshold_closing", "set-board-threshold-closing", 0.0),
        ):
            # Komma als Dezimaltrenner tolerieren - deutsche Eingabe.
            wert = parse_number(self.query_one(f"#{widget_id}", Input).value)
            settings[key] = arbeitstage if wert is None else wert

    def _split_list(self, widget_id: str) -> list[str]:
        """Zerlegt eine kommagetrennte Eingabe; Duplikate und Leeres fliegen raus."""
        values: list[str] = []
        for part in self.query_one(f"#{widget_id}", Input).value.split(","):
            name = part.strip()
            if name and name not in values:
                values.append(name)
        return values

    def _customer_list(self) -> list[str]:
        """Kundenliste aus dem Settings-Dict, defensiv gelesen."""
        raw = self._settings.get("customers")
        if not isinstance(raw, list):
            return list(DEFAULT_CUSTOMERS)
        names = [str(item).strip() for item in raw if str(item).strip()]
        return names or list(DEFAULT_CUSTOMERS)

    def _collect_customers(self) -> list[str]:
        """Zerlegt die kommagetrennte Eingabe; Duplikate und Leeres fliegen raus."""
        raw = self.query_one("#set-customers", Input).value
        names: list[str] = []
        for part in raw.split(","):
            name = part.strip()
            if name and name not in names:
                names.append(name)
        return names or list(DEFAULT_CUSTOMERS)

    def _collect_columns(self) -> list[dict[str, object]]:
        """Liest die Spaltenkonfiguration aus den Checkboxen und Textfeldern.

        Ein leer gelassenes Textfeld faellt auf die Standard-Bezeichnung
        zurueck - eine namenlose Spalte waere im Export unbrauchbar.
        """
        columns: list[dict[str, object]] = []
        for index, definition in enumerate(COLUMN_DEFAULTS):
            enabled = True
            visible = True
            label = definition.label
            with contextlib.suppress(Exception):
                enabled = self.query_one(f"#set-col-enabled-{index}", Checkbox).value
                visible = self.query_one(f"#set-col-visible-{index}", Checkbox).value
                label = self.query_one(f"#set-col-label-{index}", Input).value.strip() or definition.label
            columns.append(ExportColumn(key=definition.key, label=label, enabled=enabled, visible=visible).to_dict())
        return columns
