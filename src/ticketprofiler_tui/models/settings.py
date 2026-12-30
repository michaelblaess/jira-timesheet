"""Persistierte Benutzereinstellungen."""

from __future__ import annotations

import contextlib
import json
import logging
import re
import shutil
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, ClassVar

from ticketprofiler_tui.models.atomic_file import write_text_atomic
from ticketprofiler_tui.models.booking_category import (
    BookingCategory,
    default_categories,
    parse_categories,
    parse_ticket_categories,
)
from ticketprofiler_tui.models.export_column import ExportColumn, default_columns, parse_columns
from ticketprofiler_tui.models.secret_store import SecretStore, SecretStoreError

logger = logging.getLogger(__name__)

# Markierungsfarbe manueller Eintraege als RRGGBB (ohne fuehrendes #).
DEFAULT_MANUAL_COLOR = "FF0000"

# Vorbelegte Kundenliste - der Benutzer pflegt sie in den Einstellungen.
DEFAULT_CUSTOMERS = ("Vertrieb", "Corporate")

_HEX_COLOR = re.compile(r"^[0-9A-Fa-f]{6}$")
_RGB_TRIPLE = re.compile(r"^(\d{1,3})\s*[,;/ ]\s*(\d{1,3})\s*[,;/ ]\s*(\d{1,3})$")


def normalize_color(value: str, fallback: str = DEFAULT_MANUAL_COLOR) -> str:
    """Normalisiert eine Farbeingabe auf RRGGBB (Grossbuchstaben).

    Akzeptiert "#RRGGBB", "RRGGBB", die Kurzform "#RGB" sowie ein
    RGB-Tripel wie "255,0,0". Bei ungueltiger Eingabe kommt der Fallback
    zurueck - eine kaputte Farbe darf den Export nie sprengen.

    Args:
        value:
            Die Benutzereingabe.
        fallback:
            Rueckgabewert bei ungueltiger Eingabe.

    Returns:
        Farbe als sechsstelliger Hex-String ohne fuehrendes Doppelkreuz.
    """
    raw = (value or "").strip().lstrip("#").strip()
    if _HEX_COLOR.match(raw):
        return raw.upper()

    if len(raw) == 3 and _HEX_COLOR.match(raw * 2):
        return "".join(ch * 2 for ch in raw).upper()

    match = _RGB_TRIPLE.match(raw)
    if match is not None:
        parts = [int(g) for g in match.groups()]
        if all(0 <= p <= 255 for p in parts):
            return "".join(f"{p:02X}" for p in parts)

    return fallback


# textual-themes 0.5 hat 25 Themes umbenannt (trademark-safety pass).
# Settings-Files aelterer Versionen koennen alte Slugs gespeichert haben —
# die werden beim Laden transparent gemappt.
_LEGACY_THEME_MAP: dict[str, str] = {
    "c64": "brotkasten",
    "amiga": "boing",
    "atari-st": "gemstone",
    "ibm-terminal": "classic-terminal",
    "nextstep": "next",
    "beos": "bebox",
    "ubuntu": "bunty",
    "macos": "cupertino",
    "windows-xp": "luna",
    "msdos": "commandr",
    "solaris-cde": "motif",
    "os2-warp": "warp",
    "opensuse": "geeko",
    "linux-mint": "minty",
    "red-hat": "crimson",
    "raspberry-pi": "razzy",
    "freebsd": "beastie",
    "tudor": "fifty-eight",
    "goldfinger": "goldfinder",
    "hulk": "hulkula",
    "batman": "flughund",
    "gameboy": "brick",
    "pan-am": "clipper",
    "miami-vice": "miami",
    "martini-racing": "racing",
    "superman": "metropolis",
    "spiderman": "spiderized",
    "gulf-racing": "textual-dark",  # entferntes Theme -> Textual Default
}


@dataclass
class Settings:
    """Einstellungen gespeichert in ~/.ticketprofiler-tui/settings.json."""

    theme: str = "textual-dark"
    language: str = "de"
    jira_host: str = ""
    jira_token: str = ""
    email: str = ""
    use_legacy_api: bool = False
    proxy_url: str = ""
    logo_path: str = ""
    last_date_from: str = ""
    last_date_to: str = ""
    log_visible: bool = True
    budget_field: str = ""
    federal_state: str = "SN"
    hours_per_day: float = 8.0
    max_yearly_hours: float = 1720.0
    show_target_hours_in_export: bool = False
    # Sprache von Export und Ticket-Bericht, leer = wie die Oberflaeche.
    export_language: str = ""
    show_ticket_links_in_export: bool = False
    hourly_rate: float = 0.0
    vat_rate: float = 19.0
    year: int = 0
    vacation_days: int = 30
    config_collapsed: bool = False
    search_history: list[str] = field(default_factory=list)
    # Manuell gezogene Spaltenbreiten der Liste, Schluessel ist der Spaltenindex.
    column_widths: dict[str, int] = field(default_factory=dict)
    # Konfiguration der Export-Spalten (aktiv + Bezeichnung).
    export_columns: list[ExportColumn] = field(default_factory=default_columns)
    mark_manual_entries: bool = True
    manual_entry_color: str = DEFAULT_MANUAL_COLOR
    default_customer: str = "Vertrieb"
    # Auswahlliste fuer das Kunden-Feld im Dialog fuer manuelle Zeiten.
    customers: list[str] = field(default_factory=lambda: list(DEFAULT_CUSTOMERS))
    # Buchungsarten mit eigenem Faktor (Rufbereitschaft, Notfalleinsatz) und
    # welches Ticket zu welcher Art gehoert. Ohne Zuordnung ist alles Arbeit.
    booking_categories: list[BookingCategory] = field(default_factory=default_categories)
    ticket_categories: dict[str, str] = field(default_factory=dict)

    # --- Ticket-Ansichten ---------------------------------------------
    # Welcher Status welche Rolle hat, ist bewusst Konfiguration und keine
    # Konstante: jede Jira-Instanz fuehrt eigene Workflows. Ohne Zuordnung
    # faellt der Kern auf die Jira-Statuskategorie zurueck - groeber, aber
    # sofort brauchbar.
    board_active_status: list[str] = field(default_factory=list)
    board_backlog_status: list[str] = field(default_factory=list)
    board_handback_status: list[str] = field(default_factory=list)
    board_acceptance_status: list[str] = field(default_factory=list)
    board_closing_status: list[str] = field(default_factory=list)
    # Wirklich fertig - reiner Kontrollblick, ohne Handlungsbedarf.
    board_done_status: list[str] = field(default_factory=list)
    # Rangfolge der Prioritaeten, dringendstes zuerst. Leer = die Vorgabe
    # des Kerns, die mehrere gaengige Jira-Schemata abdeckt.
    board_priorities: list[str] = field(default_factory=list)
    # Zeitfenster der Ansicht "Meine Aktivitaeten" in Kalendertagen.
    board_window_days: int = 90
    # Ab so vielen Kalendertagen ohne Aenderung gilt ein Ticket als verwaist.
    board_stale_days: int = 180
    # Schwellen in ARBEITSTAGEN je Rolle, 0 schaltet die Rolle ab. Das sind
    # Setzungen, keine Messungen - deshalb stehen sie in der Oberflaeche.
    board_threshold_active: float = 20.0
    board_threshold_acceptance: float = 10.0
    board_threshold_closing: float = 0.0

    # --- Mein Team ----------------------------------------------------
    # --- Zertifikate --------------------------------------------------
    # Bis v1.21.0 stand in jedem httpx-Client verify=False, ohne Schalter.
    # Die Vorgabe ist jetzt "pruefen"; wer hinter einem TLS-aufbrechenden
    # Firmenproxy sitzt, traegt dessen Wurzelzertifikat als CA-Bundle ein.
    verify_ssl: bool = True
    ca_bundle: str = ""
    client_cert: str = ""
    client_key: str = ""
    client_key_password: str = ""

    # --- Tastatur -----------------------------------------------------
    # Leer heisst "noch nicht entschieden" - dann entscheidet die Plattform
    # (auf macOS der Bestandsstil, weil das System dort F3, F4 und F11 selbst
    # abfaengt). Werte: classic, function_keys.
    keymap_style: str = ""
    # Vim-Navigation in Tabellen und Scroll-Bereichen (j/k, h/l, g/G, ctrl+d/u).
    keymap_vim: bool = False
    # Eigene Belegungen des Anwenders, Aktion auf Tastenliste. Sie gewinnen
    # gegen den Stil - siehe textual_widgets.keymap.resolve_keymap.
    keymap_custom: dict[str, list[str]] = field(default_factory=dict)

    # --- Mehrere Zugaenge ---------------------------------------------
    # Der aktive steht in den Feldern oben, die uebrigen hier, siehe
    # models.profiles. Die leere Kennung gehoert dem ersten Zugang.
    profile_id: str = ""
    profile_name: str = ""
    profiles: list[dict[str, Any]] = field(default_factory=list)
    # Token und Kennwoerter in den Schluesselspeicher des Systems legen.
    use_keyring: bool = True

    # --- Mein Team ----------------------------------------------------
    # Die Merkliste in ihrer Speicherform, so wie services.team sie liest.
    # Bewusst als rohe Abbildungen und nicht als TeamMember: die
    # Einstellungen sollen den Kern nicht kennen und der Kern nicht die
    # Einstellungen. Je Eintrag stehen darin display_name und account_ids,
    # letzteres als LISTE - eine Person kann mehrere Konten fuehren.
    team_members: list[dict[str, object]] = field(default_factory=list)
    # Reiter "Neue Tickets": beim Start oeffnen und zuletzt gewaehlter Zeitraum.
    start_with_new_tickets: bool = False
    new_tickets_window: str = "1T"

    SETTINGS_DIR: Path = Path.home() / ".ticketprofiler-tui"
    SETTINGS_FILE: Path = SETTINGS_DIR / "settings.json"

    _FIELDS = (
        "theme",
        "language",
        "jira_host",
        "jira_token",
        "email",
        "use_legacy_api",
        "proxy_url",
        "logo_path",
        "last_date_from",
        "last_date_to",
        "log_visible",
        "budget_field",
        "federal_state",
        "hours_per_day",
        "max_yearly_hours",
        "show_target_hours_in_export",
        "export_language",
        "show_ticket_links_in_export",
        "hourly_rate",
        "vat_rate",
        "year",
        "vacation_days",
        "config_collapsed",
        "search_history",
        "column_widths",
        "export_columns",
        "mark_manual_entries",
        "manual_entry_color",
        "default_customer",
        "customers",
        "booking_categories",
        "ticket_categories",
        "board_active_status",
        "board_backlog_status",
        "board_handback_status",
        "board_acceptance_status",
        "board_closing_status",
        "board_done_status",
        "board_priorities",
        "board_window_days",
        "board_stale_days",
        "board_threshold_active",
        "board_threshold_acceptance",
        "board_threshold_closing",
        "team_members",
        "start_with_new_tickets",
        "new_tickets_window",
        "keymap_style",
        "keymap_vim",
        "keymap_custom",
        "verify_ssl",
        "ca_bundle",
        "client_cert",
        "client_key",
        "client_key_password",
        "profile_id",
        "profile_name",
        "profiles",
        "use_keyring",
    )

    # Diese Felder landen im Schluesselspeicher statt in der Datei.
    _SECRET_FIELDS = ("jira_token", "client_key_password")
    _store: ClassVar[SecretStore | None] = None
    # Geheimnisse, die sich beim Laden nicht lesen liessen. Sie duerfen beim
    # Speichern nicht als "geleert" gelten.
    _unreadable: ClassVar[set[str]] = set()

    @property
    def cache_key(self) -> str:
        """Schluessel des Worklog-Caches: je Konto und Zugang ein eigener."""
        return f"{self.email}_{self.profile_id}" if self.profile_id else self.email

    @classmethod
    def secret_store(cls) -> SecretStore:
        """Der Schluesselspeicher, beim ersten Zugriff geoeffnet."""
        if cls._store is None:
            cls._store = SecretStore()
        return cls._store

    @staticmethod
    def _secret_name(profile_id: str, field_name: str) -> str:
        return f"{profile_id or 'default'}:{field_name}"

    def to_dict(self) -> dict[str, object]:
        """Konvertiert die Einstellungen in ein Dictionary fuer JSON."""
        data: dict[str, object] = {name: getattr(self, name) for name in self._FIELDS}
        # Spalten sind Dataclasses - fuer JSON in Dicts wandeln.
        data["export_columns"] = [column.to_dict() for column in self.export_columns]
        data["booking_categories"] = [category.to_dict() for category in self.booking_categories]
        return data

    @staticmethod
    def load() -> Settings:
        """Laedt die Einstellungen aus der JSON-Datei.

        Gibt Default-Einstellungen zurueck bei Fehler. Migriert dabei alte
        Theme-Slugs aus textual-themes < 0.5 auf ihre aktuellen Namen
        und persistiert die Migration.
        """
        if not Settings.SETTINGS_FILE.is_file():
            return Settings()

        try:
            raw = Settings.SETTINGS_FILE.read_text(encoding="utf-8")
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise ValueError("kein JSON-Objekt")
            data = Settings._drop_wrong_types(data)
            Settings._fill_secrets(data)
            settings = Settings(
                theme=data.get("theme", "textual-dark"),
                language=data.get("language", "de"),
                jira_host=data.get("jira_host", ""),
                jira_token=data.get("jira_token", ""),
                email=data.get("email", ""),
                use_legacy_api=bool(data.get("use_legacy_api", False)),
                proxy_url=data.get("proxy_url", ""),
                logo_path=data.get("logo_path", ""),
                last_date_from=data.get("last_date_from", ""),
                last_date_to=data.get("last_date_to", ""),
                log_visible=data.get("log_visible", True),
                budget_field=data.get("budget_field", ""),
                federal_state=data.get("federal_state", "SN"),
                hours_per_day=data.get("hours_per_day", 8.0),
                max_yearly_hours=data.get("max_yearly_hours", 1720.0),
                show_target_hours_in_export=data.get("show_target_hours_in_export", False),
                export_language=str(data.get("export_language", "") or ""),
                show_ticket_links_in_export=data.get("show_ticket_links_in_export", False),
                hourly_rate=data.get("hourly_rate", 0.0),
                vat_rate=data.get("vat_rate", 19.0),
                year=data.get("year", 0),
                vacation_days=data.get("vacation_days", 30),
                config_collapsed=data.get("config_collapsed", False),
                search_history=[str(x) for x in data.get("search_history", []) if isinstance(x, str)],
                column_widths=Settings._parse_column_widths(data.get("column_widths")),
                export_columns=parse_columns(data.get("export_columns")),
                mark_manual_entries=bool(data.get("mark_manual_entries", True)),
                manual_entry_color=normalize_color(str(data.get("manual_entry_color", DEFAULT_MANUAL_COLOR))),
                default_customer=str(data.get("default_customer", "Vertrieb")),
                customers=Settings._parse_customers(data.get("customers")),
                booking_categories=parse_categories(data.get("booking_categories")),
                ticket_categories=parse_ticket_categories(data.get("ticket_categories")),
                board_active_status=Settings._parse_str_list(data.get("board_active_status")),
                board_backlog_status=Settings._parse_str_list(data.get("board_backlog_status")),
                board_handback_status=Settings._parse_str_list(data.get("board_handback_status")),
                board_acceptance_status=Settings._parse_str_list(data.get("board_acceptance_status")),
                board_closing_status=Settings._parse_str_list(data.get("board_closing_status")),
                board_done_status=Settings._parse_str_list(data.get("board_done_status")),
                board_priorities=Settings._parse_str_list(data.get("board_priorities")),
                board_window_days=Settings._parse_int(data.get("board_window_days"), 90),
                board_stale_days=Settings._parse_int(data.get("board_stale_days"), 180),
                board_threshold_active=Settings._parse_float(data.get("board_threshold_active"), 20.0),
                board_threshold_acceptance=Settings._parse_float(data.get("board_threshold_acceptance"), 10.0),
                board_threshold_closing=Settings._parse_float(data.get("board_threshold_closing"), 0.0),
                team_members=Settings._parse_team(data.get("team_members")),
                start_with_new_tickets=bool(data.get("start_with_new_tickets", False)),
                new_tickets_window=str(data.get("new_tickets_window", "1T") or "1T"),
                keymap_style=str(data.get("keymap_style", "") or ""),
                keymap_vim=bool(data.get("keymap_vim", False)),
                keymap_custom=Settings._parse_keymap_custom(data.get("keymap_custom")),
                verify_ssl=bool(data.get("verify_ssl", True)),
                ca_bundle=str(data.get("ca_bundle", "") or ""),
                client_cert=str(data.get("client_cert", "") or ""),
                client_key=str(data.get("client_key", "") or ""),
                client_key_password=str(data.get("client_key_password", "") or ""),
                profile_id=str(data.get("profile_id", "") or ""),
                profile_name=str(data.get("profile_name", "") or ""),
                profiles=Settings._parse_profiles(data.get("profiles")),
                use_keyring=bool(data.get("use_keyring", True)),
            )
        except Exception as exc:
            logger.warning("Settings konnten nicht geladen werden: %s", exc)
            Settings._keep_broken_file()
            return Settings()

        # Legacy-Theme-Slug migrieren
        if settings.theme in _LEGACY_THEME_MAP:
            settings.theme = _LEGACY_THEME_MAP[settings.theme]
            settings.save()

        return settings

    @staticmethod
    def _drop_wrong_types(data: dict[str, Any]) -> dict[str, Any]:
        """Wirft Felder mit unpassendem Typ weg, damit der Rest erhalten bleibt.

        Ein einziges verdorbenes Feld hat frueher alle Einstellungen auf die
        Vorgabe gesetzt, und das naechste Speichern hat Host und Token dann
        endgueltig ueberschrieben.

        Args:
            data:
                Der Inhalt der Datei.

        Returns:
            Die Felder, deren Typ zur Vorgabe passt. Zahlen duerfen auch als
            Text dastehen und werden umgerechnet.
        """
        result: dict[str, Any] = {}
        defaults = Settings().to_dict()
        for name, value in data.items():
            default = defaults.get(name)
            if default is None or isinstance(value, type(default)):
                result[name] = value
                continue
            if isinstance(default, bool) and isinstance(value, int):
                result[name] = bool(value)
                continue
            if isinstance(default, int | float) and isinstance(value, int | float | str):
                try:
                    number = float(value)
                    result[name] = int(number) if isinstance(default, int) else number
                    continue
                except (ValueError, OverflowError):
                    pass
            logger.warning("Einstellung %s hat einen unbrauchbaren Wert, es gilt die Vorgabe", name)
        return result

    @staticmethod
    def _parse_profiles(raw: object) -> list[dict[str, Any]]:
        """Liest die uebrigen Zugaenge defensiv, fehlende Felder kommen aus der Vorgabe."""
        if not isinstance(raw, list):
            return []
        defaults = Settings().to_dict()
        result: list[dict[str, Any]] = []
        for item in raw:
            if not isinstance(item, dict) or not isinstance(item.get("profile_id"), str):
                continue
            entry = {key: value for key, value in defaults.items() if key in item}
            entry.update(Settings._drop_wrong_types(item))
            entry["ticket_categories"] = parse_ticket_categories(item.get("ticket_categories"))
            entry["team_members"] = Settings._parse_team(item.get("team_members"))
            entry.setdefault("profile_name", "")
            result.append(entry)
        return result

    @staticmethod
    def _secret_holders(data: dict[str, Any]) -> list[dict[str, Any]]:
        """Die Abbildungen, die Geheimnisse tragen: der aktive Zugang und alle uebrigen."""
        others = data.get("profiles")
        return [data, *(entry for entry in others if isinstance(entry, dict))] if isinstance(others, list) else [data]

    @staticmethod
    def _fill_secrets(data: dict[str, Any]) -> None:
        """Holt Token und Kennwoerter aus dem Schluesselspeicher in die geladenen Daten.

        In der Datei steht je Geheimnis nur der Vermerk, dass es dort liegt.
        """
        Settings._unreadable = set()
        for holder in Settings._secret_holders(data):
            for field_name in holder.pop("secrets_in_keyring", None) or []:
                name = Settings._secret_name(str(holder.get("profile_id", "") or ""), str(field_name))
                try:
                    holder[str(field_name)] = Settings.secret_store().read(name)
                except SecretStoreError as exc:
                    logger.warning("Schluesselspeicher nicht lesbar (%s): %s", name, exc)
                    Settings._unreadable.add(name)

    @staticmethod
    def _extract_secrets(data: dict[str, Any], use_keyring: bool) -> None:
        """Verschiebt Token und Kennwoerter vor dem Schreiben in den Schluesselspeicher.

        Klappt das nicht, bleiben sie in der Datei - ein verlorener Zugang waere
        schlimmer als der bisherige Zustand.
        """
        store = Settings.secret_store()
        if not store.available and not Settings._unreadable:
            return
        for holder in Settings._secret_holders(data):
            stored: list[str] = []
            for field_name in Settings._SECRET_FIELDS:
                name = Settings._secret_name(str(holder.get("profile_id", "") or ""), field_name)
                value = str(holder.get(field_name, "") or "")
                if not value and name in Settings._unreadable:
                    stored.append(field_name)
                    continue
                if not store.available:
                    continue
                try:
                    store.write(name, value if use_keyring else "")
                except SecretStoreError as exc:
                    logger.warning("Schluesselspeicher nicht beschreibbar (%s): %s", name, exc)
                    continue
                if value and use_keyring:
                    holder[field_name] = ""
                    stored.append(field_name)
            if stored:
                holder["secrets_in_keyring"] = stored

    @staticmethod
    def forget_secrets(profile_id: str) -> None:
        """Loescht Token und Kennwort eines entfernten Zugangs aus dem Schluesselspeicher."""
        for field_name in Settings._SECRET_FIELDS:
            with contextlib.suppress(SecretStoreError):
                Settings.secret_store().write(Settings._secret_name(profile_id, field_name), "")

    @staticmethod
    def _keep_broken_file() -> None:
        """Legt eine unlesbare Einstellungsdatei beiseite, bevor sie ueberschrieben wird."""
        source = Settings.SETTINGS_FILE
        target = source.with_name(f"settings-defekt-{datetime.now():%Y%m%d-%H%M%S}.json")
        try:
            shutil.copy2(source, target)
        except OSError as exc:
            logger.warning("Defekte Settings konnten nicht gesichert werden: %s", exc)

    @staticmethod
    def _parse_customers(raw: object) -> list[str]:
        """Liest die Kundenliste defensiv; leere Eintraege fliegen raus."""
        if not isinstance(raw, list):
            return list(DEFAULT_CUSTOMERS)
        names = [str(item).strip() for item in raw if str(item).strip()]
        return names or list(DEFAULT_CUSTOMERS)

    @staticmethod
    def _parse_keymap_custom(raw: object) -> dict[str, list[str]]:
        """Liest die eigenen Tastenbelegungen defensiv aus dem JSON.

        Args:
            raw:
                Der rohe Wert aus der Datei. Erwartet wird Aktion auf
                Tastenliste, eine einzelne Taste als Text ist auch erlaubt.

        Returns:
            Die bereinigten Eintraege. Was nicht passt, faellt weg statt die
            ganze Datei unbrauchbar zu machen - die inhaltliche Pruefung
            macht spaeter resolve_keymap und meldet sie ins Log.
        """
        if not isinstance(raw, dict):
            return {}

        eigene: dict[str, list[str]] = {}
        for aktion, wert in raw.items():
            if not isinstance(aktion, str) or not aktion.strip():
                continue
            tasten = [wert] if isinstance(wert, str) else wert
            if not isinstance(tasten, list):
                continue
            bereinigt = [str(taste).strip() for taste in tasten if isinstance(taste, str) and str(taste).strip()]
            if bereinigt:
                eigene[aktion.strip()] = bereinigt
        return eigene

    @staticmethod
    def _parse_str_list(raw: object) -> list[str]:
        """Liest eine Liste von Zeichenketten defensiv aus dem JSON.

        Args:
            raw:
                Der rohe Wert aus der Datei.

        Returns:
            Die bereinigten Eintraege, leere fliegen raus. Kein Rueckfall auf
            eine Vorgabe: eine leere Statusliste ist eine gueltige Angabe
            (dann greift die Statuskategorie), keine fehlende.
        """
        if not isinstance(raw, list):
            return []
        return [str(item).strip() for item in raw if str(item).strip()]

    @staticmethod
    def _parse_team(raw: object) -> list[dict[str, object]]:
        """Liest die Merkliste "Mein Team" defensiv aus dem JSON.

        Geprueft wird hier nur die Form, nicht der Inhalt: ob eine Kennung
        brauchbar ist, entscheidet services.team beim Aufbau der Liste. Was
        hier durchkommt, ist eine Abbildung mit Namen und mindestens einer
        Kennung - alles andere waere ein Eintrag, der spaeter als leere
        Ansicht erscheint und wie "nichts zu tun" aussieht.

        Args:
            raw:
                Der rohe Wert aus der Datei.

        Returns:
            Die brauchbaren Eintraege in der Speicherform.
        """
        if not isinstance(raw, list):
            return []
        members: list[dict[str, object]] = []
        for entry in raw:
            if not isinstance(entry, dict):
                continue
            name = str(entry.get("display_name") or "").strip()
            ids = [str(value).strip() for value in (entry.get("account_ids") or []) if str(value).strip()]
            if not name or not ids:
                continue
            members.append(
                {
                    "display_name": name,
                    "account_ids": ids,
                    "email": str(entry.get("email") or ""),
                    "avatar_url": str(entry.get("avatar_url") or ""),
                }
            )
        return members

    @staticmethod
    def _parse_int(raw: object, fallback: int) -> int:
        """Liest eine ganze Zahl defensiv, mit Rueckfall auf die Vorgabe."""
        if isinstance(raw, bool) or not isinstance(raw, int | float | str):
            return fallback
        try:
            return int(raw)
        except ValueError:
            return fallback

    @staticmethod
    def _parse_float(raw: object, fallback: float) -> float:
        """Liest eine Kommazahl defensiv, mit Rueckfall auf die Vorgabe."""
        if isinstance(raw, bool) or not isinstance(raw, int | float | str):
            return fallback
        try:
            return float(raw)
        except ValueError:
            return fallback

    @staticmethod
    def _parse_column_widths(raw: object) -> dict[str, int]:
        """Liest die gespeicherten Spaltenbreiten defensiv aus dem JSON."""
        if not isinstance(raw, dict):
            return {}
        return {str(key): int(value) for key, value in raw.items() if isinstance(value, int) and value > 0}

    def save(self) -> None:
        """Speichert die Einstellungen in die JSON-Datei."""
        try:
            Settings.SETTINGS_DIR.mkdir(parents=True, exist_ok=True)
            # Token und Stunden gehen andere Benutzer des Rechners nichts an (wirkt auf Linux und macOS)
            Settings.SETTINGS_DIR.chmod(0o700)
            data = self.to_dict()
            data["profiles"] = [dict(entry) for entry in self.profiles]
            Settings._extract_secrets(data, self.use_keyring)
            write_text_atomic(Settings.SETTINGS_FILE, json.dumps(data, indent=2, ensure_ascii=False))
        except Exception as exc:
            logger.warning("Settings konnten nicht gespeichert werden: %s", exc)
