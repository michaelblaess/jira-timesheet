"""Textual App — Hauptanwendung fuer TicketProfiler."""

from __future__ import annotations

import asyncio
import contextlib
import copy
import dataclasses
import re
import time
import traceback
import webbrowser
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from rich.markup import escape
from textual import work
from textual.app import App, ComposeResult
from textual.timer import Timer
from textual.widget import Widget
from textual.widgets import DataTable, Footer, Header, TabbedContent, TabPane
from textual_widgets import (
    DISCLAIMER_VERSION,
    AboutScreen,
    ClickableLinksMixin,
    ContextMenuItem,
    ContextMenuScreen,
    CrashGuard,
    DisclaimerScreen,
    DisclaimerStore,
    HorizontalSplitter,
    KeyBinding,
    KeymapProblem,
    LogPanel,
    LogRouter,
    StatusItem,
)

from ticketprofiler_tui import __author__, __version__, __year__, keymap
from ticketprofiler_tui.i18n import REDACTED_MONEY, current_language, format_eur, format_number, t, use_language
from ticketprofiler_tui.models.booking_category import BookingCategory, parse_categories, parse_ticket_categories
from ticketprofiler_tui.models.export_column import parse_columns
from ticketprofiler_tui.models.export_format import DEFAULT_FORMAT, format_for_path
from ticketprofiler_tui.models.profiles import (
    active_name,
    add_profile,
    profile_names,
    remove_profile,
    rename_profile,
    switch_profile,
)
from ticketprofiler_tui.models.settings import Settings, normalize_color
from ticketprofiler_tui.models.ticket_lifecycle import TicketLifecycleData
from ticketprofiler_tui.models.timesheet import Timesheet, WorklogEntry
from ticketprofiler_tui.screens.confirm_screen import ConfirmScreen
from ticketprofiler_tui.screens.keymap_screen import KeymapScreen
from ticketprofiler_tui.screens.manual_entry_screen import ManualEntryResult
from ticketprofiler_tui.screens.profiles_screen import ProfileAction, ProfileChoice, ProfilesScreen
from ticketprofiler_tui.services.anonymizer import FAKE_EMAIL, FAKE_HOST
from ticketprofiler_tui.services.booking import BookingResolver
from ticketprofiler_tui.services.cache_service import CacheService
from ticketprofiler_tui.services.forecast import (
    ForecastPlan,
    build_booking_forecast,
    build_forecast,
    rest_in_month,
    total_rest,
)
from ticketprofiler_tui.services.holiday_service import HolidayService
from ticketprofiler_tui.services.jira_client import JiraClient, JiraClientError
from ticketprofiler_tui.services.manual_entry_service import ManualEntry, ManualEntryService
from ticketprofiler_tui.services.month_cache import reconcile
from ticketprofiler_tui.services.ssl_support import TlsSettings, tls_from_settings
from ticketprofiler_tui.services.team import Roster, TeamMember, add_person, from_storage, to_storage
from ticketprofiler_tui.services.ticket_board import AccountIdError, Board, Group, Marker, Role, check_account_id
from ticketprofiler_tui.services.ticket_board import Ticket as BoardTicket
from ticketprofiler_tui.services.ticket_board_loader import (
    MODE_ASSIGNED,
    MODE_RELEVANT,
    MODE_TEAM,
    config_from,
    load_board,
    load_new_tickets,
    load_statistics,
)
from ticketprofiler_tui.services.timesheet_service import TimesheetService
from ticketprofiler_tui.widgets.booking_style import category_color, compact_hours
from ticketprofiler_tui.widgets.calendar_view import CalendarView
from ticketprofiler_tui.widgets.config_panel import ConfigPanel
from ticketprofiler_tui.widgets.new_tickets_panel import NewTicketsPanel
from ticketprofiler_tui.widgets.summary_panel import SummaryPanel, forecast_items
from ticketprofiler_tui.widgets.ticket_board_table import TicketBoardTable
from ticketprofiler_tui.widgets.ticket_stats_panel import TicketStatsPanel
from ticketprofiler_tui.widgets.timesheet_table import TimesheetTable
from ticketprofiler_tui.widgets.year_panel import YearPanel

try:
    from textual_themes import THEME_DISPLAY_NAMES
    from textual_themes import register_all as register_themes
except ImportError:
    register_themes = None  # type: ignore[assignment]
    THEME_DISPLAY_NAMES: dict[str, str] = {}  # type: ignore[no-redef]

# Projekt-Repository (im About-Dialog verlinkt).
# Ticketnummern im Log, fuer die Zensur im Screenshot-Modus.
_TICKET_KEY = re.compile(r"\b[A-Z][A-Z0-9_]+-\d+\b")

_REPO_URL = "https://github.com/michaelblaess/ticketprofiler-tui"

# Wartezeit nach einem Monatswechsel, bevor abgerufen wird. Blaettert der
# Anwender mehrere Monate weiter, startet nur der letzte Stand einen Abruf.
_MONTH_DEBOUNCE_SECONDS = 0.35

# Reiter-Kennung je Ticket-Ansicht. Ausserhalb dieser beiden Reiter gibt es
# kein Board, und die zugehoerigen Tastenkuerzel bleiben stumm.
_BOARD_TABS: dict[str, str] = {
    "tab-assigned": MODE_ASSIGNED,
    "tab-relevant": MODE_RELEVANT,
    "tab-team": MODE_TEAM,
}

# Reiter, die die Monatsdaten zeigen. Laeuft ein Abruf, waehrend einer von
# ihnen im Vordergrund steht, darf er die Anzeige anfassen - sonst nicht.
_TIMESHEET_TABS: frozenset[str] = frozenset({"tab-list", "tab-calendar"})

# Praefix der Kontextmenue-Aktionen "Tickets von ... anzeigen". Dahinter steht
# die Nummer der Person in self._menu_people, nicht ihre accountId.
_PERSON_ACTION = "person-"
# Praefix der Aktionen "... zu meinem Team hinzufuegen", ebenfalls mit der Nummer.
_TEAM_ADD_ACTION = "team-add-"


def visible_missing_days(missing_days: list[tuple[date, str]], today: date) -> list[tuple[date, str]]:
    """Filtert die Tage ohne Buchung auf das, was in der Anzeige fehlt.

    Eine Luecke gilt nur fuer vergangene Arbeitstage - fuer heute und die
    kommenden Tage kann noch nichts fehlen. Feiertage bleiben immer stehen.
    Der Export rechnet weiter mit der vollstaendigen Liste, wie in der
    Qt-Fassung.

    Args:
        missing_days: (Datum, Grund) aus HolidayService.get_missing_workdays.
        today: Stichtag, in der Anwendung date.today().

    Returns:
        Die gefilterte Liste in derselben Reihenfolge.
    """
    # Der Em-Dash im Grund markiert die Luecke, siehe get_missing_workdays.
    return [(day, reason) for day, reason in missing_days if "\u2014" not in reason or day < today]


class TicketProfilerApp(CrashGuard, ClickableLinksMixin, LogRouter, App[None]):
    """TUI fuer Jira Stundenzettel."""

    # Auf niedrigen Terminals weicht das Log, sonst schiebt es Kopf und Reiter
    # aus dem Bild.
    VERTICAL_BREAKPOINTS = [(0, "-low"), (34, "-tall")]  # noqa: RUF012
    HORIZONTAL_BREAKPOINTS = [(0, "-narrow"), (110, "-wide")]  # noqa: RUF012
    CSS_PATH = "app.tcss"
    TITLE = f"TicketProfiler v{__version__} ({__year__})"

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)

        if register_themes is not None:
            register_themes(self)

        self._settings = Settings.load()
        # Ein gespeichertes Theme kann verschwunden sein: die Bibliothek wurde
        # herabgestuft, das Theme umbenannt, oder es kam aus einer noch nicht
        # veroeffentlichten Fassung. Ohne diese Pruefung wirft Textual
        # InvalidThemeError und die Anwendung startet gar nicht mehr.
        self._discarded_theme = ""
        if self._settings.theme in self.available_themes:
            self.theme = self._settings.theme
        elif self._settings.theme:
            self._discarded_theme = self._settings.theme

        # Zustimmung zum Haftungshinweis liegt neben den Einstellungen.
        self._disclaimer_pending = False
        self._disclaimer = DisclaimerStore(Settings.SETTINGS_DIR / "disclaimer.json")

        # CrashGuard: lokalisierter Fehler-Dialog statt Total-Absturz.
        self.crash_guard_lang = current_language()

        self._timesheet: Timesheet | None = None
        self._missing_days: list[tuple[date, str]] = []
        self._holidays: set[date] = set()
        # Die zuletzt geholten Jira-Buchungen samt Herkunft. Damit braucht eine
        # manuelle Zeit im laufenden Monat keinen neuen Abruf - der Monat liegt
        # nie im Cache, und offline waere der Eintrag sonst nicht zu sehen.
        self._fetched: tuple[tuple[object, ...], list[WorklogEntry]] | None = None
        self._generating = False
        # Laufzaehler je Abruf - siehe _generate(). Trennt den juengsten Lauf
        # von abgebrochenen Vorgaengern.
        self._generate_run = 0
        # Timer, der die Monats-Navigation entprellt (schnelles Blaettern soll
        # nicht pro Tastendruck einen Abruf starten und sofort abbrechen).
        self._month_timer: Timer | None = None
        self._anonymized = False
        # Roh-Log-Zeilen (unzensiert) - ermoeglichen das Neu-Rendern des Logs
        # beim Umschalten der Anonymisierung.
        self._log_lines: list[str] = []
        # Toggle-Zustand fuer den blinkenden Footer-Hinweis (siehe on_mount).
        self._attention_on = False
        # Zuletzt im Speichern-Dialog gewaehltes Verzeichnis (Default: Desktop).
        self._last_export_dir = str(Path.home() / "Desktop")
        # Manuell erfasste Zeiten (SQLite) - bewusst getrennt vom Jira-Cache,
        # der ausschliesslich abbildet was Jira geliefert hat.
        # Pfad AUSDRUECKLICH mitgeben, nicht den Default der Dataclass nehmen.
        # Der Default steckt im erzeugten __init__ und laesst sich nicht mehr
        # umbiegen: ein monkeypatch auf ManualEntryService.db_path bleibt
        # wirkungslos, die Anwendung oeffnet dann weiter die echte Datei unter
        # ~/.ticketprofiler-tui. Ueber Settings.SETTINGS_DIR greift dagegen
        # dieselbe Umleitung wie fuer Einstellungen und Cache.
        self._manual_entries = ManualEntryService(
            db_path=Settings.SETTINGS_DIR / "manual-entries.db", profile=self._settings.profile_id
        )
        # Id des Eintrags, fuer den gerade die Loesch-Rueckfrage offen ist.
        self._pending_delete_id = 0
        # Zwischenspeicher zwischen Abruf und Speichern-Dialog der Ticket-Analyse.
        self._ticket_data: TicketLifecycleData | None = None
        # Kontext der Zeile, auf der das Kontextmenue geoeffnet wurde.
        self._menu_entry: WorklogEntry | None = None
        self._menu_date: date | None = None
        # Ticket-Ansichten: je Ansicht ein Lade-Merker, damit ein Reiter beim
        # ersten Ansehen genau einmal abruft. Ein Abruf kostet Minuten - beim
        # Hin- und Herwechseln darf er nicht jedes Mal neu starten.
        self._board_loaded: dict[str, bool] = dict.fromkeys(_BOARD_TABS.values(), False)
        self._stats_loaded = False
        # Die echten Ansichten. Angezeigt wird je nach Modus eine
        # anonymisierte Kopie - das Original bleibt hier, damit sich der
        # Screenshot-Modus verlustfrei zurueckschalten laesst.
        self._real_boards: dict[str, Board | None] = dict.fromkeys(_BOARD_TABS.values())
        # Fuer welches Jahr die Jahresansicht geladen ist. None heisst: noch
        # nichts geladen (oder verworfen), der naechste Blick holt es.
        self._year_loaded_for: int | None = None
        # Laufender Jahres-Abruf und Fassung: wird das Jahr waehrenddessen
        # verworfen, darf der alte Lauf es nicht als geladen vermerken.
        self._year_loading_for: int | None = None
        self._year_version = 0
        # Ticket der Zeile, auf der das Kontextmenue der Ansicht steht.
        self._menu_ticket: BoardTicket | None = None
        # Personen des zuletzt geoeffneten Kontextmenues, als (Name, accountId).
        self._menu_people: list[tuple[str, str]] = []
        # Person im Reiter "Mein Team", die nicht auf der Merkliste steht.
        self._team_guest: TeamMember | None = None
        # Reiter "Neue Tickets": geladen-Flag und die echte Liste - im
        # Screenshot-Modus zeigt das Widget eine Kopie.
        self._new_loaded = False
        self._real_new: list[BoardTicket] | None = None

        # Planungsmodus: lebt nur in der Sitzung, wird nie gespeichert.
        self._forecast_plan: ForecastPlan | None = None
        # Letzte Planung als Vorbelegung, wenn sie per Taste ausgeschaltet wurde.
        self._forecast_last: ForecastPlan | None = None
        # Stand der Einstellungen beim Oeffnen des Dialogs.
        self._settings_snapshot: dict[str, object] = {}

        # Beanstandungen aus der Tastenbelegung. Sie gehoeren ins Log, nicht in
        # einen Dialog - sie betreffen die Einstellungsdatei, nicht den Vorgang.
        # Beim Binden gibt es das LogPanel noch nicht, deshalb erst in on_mount.
        self._keymap_problems: tuple[KeymapProblem, ...] = ()
        self._key_bindings: dict[str, KeyBinding] = {}
        self._apply_keymap()

    @property
    def vim_navigation(self) -> bool:
        """Ob die Vim-Navigation in Tabellen und Scroll-Bereichen aktiv ist.

        Die Tabellen fragen das beim Einhaengen ab, statt einen globalen
        Schalter zu lesen - so bleibt der Zustand an den Einstellungen und
        nicht an einem Modul.
        """
        return bool(self._settings.keymap_vim)

    @property
    def tls_settings(self) -> TlsSettings:
        """Die TLS-Angaben fuer den Jira-Client.

        Oeffentlich, weil zwei Widgets sie brauchen und ueber `self.app`
        abholen - ein Attributzugriff statt eines Imports, damit die
        Schichtgrenze zwischen Oberflaeche und Kern haelt.

        Returns:
            Die Angaben als eigene Dataclass.
        """
        return tls_from_settings(self._settings)

    def _key_hint(self, action: str) -> str:
        """Liefert die Taste einer Aktion, so wie sie in einer Meldung stehen soll.

        Meldungen wie "Druecke X fuer Settings" duerfen die Taste nicht fest
        eingebaut haben - sie haengt am gewaehlten Stil und an den eigenen
        Belegungen des Anwenders. Bis v1.21.0 nannten drei Texte sogar [G],
        eine Taste, die es seit v1.20.0 gar nicht mehr gibt.

        Args:
            action: Der Name der Aktion.

        Returns:
            Die erste Taste der Aktion in ihrer Footer-Schreibweise, einzelne
            Buchstaben gross. Leerer Text, wenn die Aktion keine Taste hat -
            dann steht in der Meldung nichts statt einer falschen Taste.
        """
        binding = self._key_bindings.get(action)
        if binding is None:
            return ""
        taste = keymap.key_display(binding.keys[0])
        return taste.upper() if len(taste) == 1 else taste

    def _apply_keymap(self) -> None:
        """Bindet die Tasten der aktiven Belegung.

        Class-level ``BINDINGS`` scheiden aus zwei Gruenden aus: Sie koennen
        kein ``t()`` nutzen, und der Stil steht erst fest, wenn die
        Einstellungen geladen sind. Welche Taste welche Aktion ausloest, steht
        in `ticketprofiler_tui.keymap`, die Mechanik dahinter in
        `textual_widgets.keymap`.
        """
        resolved = keymap.resolve(self._settings)
        self._keymap_problems = resolved.problems
        self._key_bindings = dict(resolved.bindings)

        for action, binding in resolved.bindings.items():
            self._bindings.bind(
                ",".join(binding.keys),
                action,
                t(keymap.LABEL_KEYS.get(action, action)),
                key_display=keymap.key_display(binding.keys[0]),
                show=binding.show,
                priority=binding.priority,
            )

        # Footer-Tooltips - BindingsMap.bind() nimmt kein tooltip-Argument,
        # also nachtraeglich per dataclasses.replace setzen.
        self._apply_binding_tooltips()

    def _apply_binding_tooltips(self) -> None:
        """Ergaenzt jedes Footer-Binding um einen lokalisierten Tooltip.

        ``BindingsMap.bind()`` akzeptiert kein ``tooltip``-Argument, also wird
        nachtraeglich ueber ``key_to_bindings`` iteriert und die Felder via
        ``dataclasses.replace`` ersetzt (``Binding`` ist frozen).
        """
        binding_tooltips = {action: t(key) for action, key in keymap.TOOLTIP_KEYS.items()}
        for key, bindings_list in self._bindings.key_to_bindings.items():
            for i, binding in enumerate(bindings_list):
                tooltip = binding_tooltips.get(binding.action)
                if tooltip:
                    self._bindings.key_to_bindings[key][i] = dataclasses.replace(binding, tooltip=tooltip)

    def _handle_exception(self, error: Exception) -> None:
        """Schreibt den Traceback auf Platte, bevor der CrashGuard-Dialog laeuft.

        Der CrashGuard zeigt den Traceback nur im ErrorScreen an. Crasht dieser
        beim Re-Layout selbst mit (struktureller Defekt), geht der Bericht sonst
        verloren und der naechste Absturz ist wieder undiagnostizierbar. Die
        Datei ueberlebt auch den harten Textual-Absturzpfad.
        """
        with contextlib.suppress(Exception):
            self._persist_crash(error)
        super()._handle_exception(error)

    def _persist_crash(self, error: BaseException) -> None:
        """Haengt den Traceback mit Zeitstempel an die Crash-Log-Datei an."""
        report = "".join(traceback.format_exception(type(error), error, error.__traceback__))
        path = Settings.SETTINGS_DIR / "last-crash.txt"
        path.parent.mkdir(parents=True, exist_ok=True)
        header = f"\n===== {datetime.now():%Y-%m-%d %H:%M:%S} - ticketprofiler-tui v{__version__} =====\n"
        with path.open("a", encoding="utf-8") as handle:
            handle.write(header + report)

    def compose(self) -> ComposeResult:
        """Erstellt das UI-Layout."""
        yield Header()
        yield ConfigPanel(self._settings, id="config-panel")
        # Fuer den Blick am Morgen: auf Wunsch gleich die neuen Tickets zeigen.
        # Ueber initial - ein spaeteres Umschalten in on_mount ueberschreibt
        # TabbedContent beim Aufbau wieder mit dem ersten Reiter.
        initial = "tab-new" if self._settings.start_with_new_tickets else ""
        with TabbedContent(id="view-tabs", initial=initial):
            with TabPane(t("tab.list"), id="tab-list"):
                yield TimesheetTable(
                    hours_per_day=self._settings.hours_per_day,
                    jira_host=self._settings.jira_host,
                    search_history=self._settings.search_history,
                    column_widths=self._settings.column_widths,
                    mark_manual=self._settings.mark_manual_entries,
                    manual_color=self._settings.manual_entry_color,
                    columns=self._settings.export_columns,
                    default_customer=self._settings.default_customer,
                    id="timesheet-table",
                )
            with TabPane(t("tab.calendar"), id="tab-calendar"):
                yield CalendarView(
                    hours_per_day=self._settings.hours_per_day,
                    jira_host=self._settings.jira_host,
                    id="calendar-view",
                )
            with TabPane(t("tab.year"), id="tab-year"):
                # Laedt nicht beim Start, sondern beim ersten Ansehen - zwoelf
                # Monate kosten Zeit, und wer nur den laufenden Monat will,
                # soll nicht darauf warten (wie bei den Ticket-Ansichten).
                yield YearPanel(id="year-panel")
            with TabPane(t("tab.tickets_assigned"), id="tab-assigned"):
                yield TicketBoardTable(
                    MODE_ASSIGNED,
                    jira_host=self._settings.jira_host,
                    id="board-assigned",
                )
                # Die Auswertung gibt es nur zu den eigenen Tickets: die
                # Historie fremder Tickets sagt nichts ueber die eigene Lage.
                yield TicketStatsPanel(MODE_ASSIGNED, id="board-stats")
            with TabPane(t("tab.tickets_relevant"), id="tab-relevant"):
                yield TicketBoardTable(
                    MODE_RELEVANT,
                    jira_host=self._settings.jira_host,
                    id="board-relevant",
                )
            with TabPane(t("tab.tickets_team"), id="tab-team"):
                # Ohne Auswertung und ohne Pile of Shame: was das Jira-Board
                # zeigt, zeigt diese Ansicht auch, mehr nicht.
                yield TicketBoardTable(
                    MODE_TEAM,
                    jira_host=self._settings.jira_host,
                    members=self._member_names(),
                    id="board-team",
                )
            with TabPane(t("tab.new_tickets"), id="tab-new"):
                yield NewTicketsPanel(
                    members=self._member_names(),
                    window=self._settings.new_tickets_window,
                    id="new-tickets",
                )
        yield SummaryPanel(hint=t("summary.generate_hint", shortcut=self._key_hint("refresh")), id="summary-panel")
        yield HorizontalSplitter(target_id="view-tabs", min_size=10, id="log-splitter")
        yield LogPanel(lang=current_language(), export_name="ticketprofiler-tui", id="log-panel")
        yield Footer()

    def on_mount(self) -> None:
        """Initialisierung nach dem Starten."""
        if not self._settings.log_visible:
            self.query_one("#log-panel", LogPanel).add_class("-log-hidden")
            self.query_one("#log-splitter", HorizontalSplitter).add_class("-log-hidden")

        self._show_profile_name()
        self._write_log(t("log.ready", shortcut=self._key_hint("refresh")))
        self._log_theme()
        self._apply_booking_categories()
        self._log_keymap_problems()

        if not self._settings.jira_host or not self._settings.jira_token:
            self._write_log(t("log.hint_settings", shortcut=self._key_hint("show_settings")))

        # Blinkender Footer-Hinweis lenkt den Blick auf die naechste sinnvolle
        # Aktion: fehlen Settings, blinkt "s". Manuelles Toggle per Timer statt
        # ANSI-blink, damit es auch auf Windows Terminal funktioniert.
        self.set_interval(0.6, self._tick_attention)

        self._ask_disclaimer()

        # Der Stundenzettel laedt von selbst, wie die Ticket-Ansichten auch.
        # Zwei Bedingungen dafuer:
        #
        # * NUR mit vollstaendigem Zugang. Ohne Host, Mailadresse und Token
        #   gibt es nichts zu holen, und ein Abruf endete in einer
        #   Fehlermeldung, die niemand angefordert hat.
        # * OHNE force_refresh, also aus dem Cache, wenn er den Zeitraum
        #   kennt. Beim Start steht der zuletzt benutzte Zeitraum - der liegt
        #   ueblicherweise vor, und dann kostet das Laden nichts. F5 erzwingt
        #   den frischen Abruf, wenn er gebraucht wird.
        #
        # Und erst nach der Zustimmung zum Haftungshinweis, siehe _on_disclaimer.
        if self._disclaimer_pending is False:
            self._first_load()

        self._new_panel().set_workday_check(HolidayService(self._settings.federal_state).is_workday)

    def _first_load(self) -> None:
        """Laedt den zuletzt benutzten Zeitraum, wenn der Zugang vollstaendig ist."""
        if self._settings_complete():
            self._generate(force_refresh=False)

    def _ask_disclaimer(self) -> None:
        """Holt den Haftungshinweis ein, solange er nicht (in dieser Fassung) bestaetigt ist."""
        if self._disclaimer.accepted_version == DISCLAIMER_VERSION:
            return
        self._disclaimer_pending = True
        lang = current_language()
        self.push_screen(
            DisclaimerScreen(
                app_name=f"ticketprofiler-tui {__version__}",
                lang=lang,
                author=__author__,
                # Der Standardtext des Widgets beschreibt Scanner, die Last auf
                # fremden Servern erzeugen. Hier geht es stattdessen um den
                # Zugriff auf fremde Arbeitszeit-Daten - daher eigener Wortlaut.
                title=t("disclaimer.title"),
                intro=t("disclaimer.intro"),
                duties=(
                    t("disclaimer.duty_authorisation"),
                    t("disclaimer.duty_foreign_data"),
                    t("disclaimer.duty_export"),
                ),
                footer=f"© {__year__} {__author__} · github.com/michaelblaess/ticketprofiler-tui",
            ),
            callback=self._on_disclaimer,
        )

    def _on_disclaimer(self, accepted: bool | None) -> None:
        """Ohne Zustimmung wird das Programm beendet - der Hinweis ist nicht optional."""
        if not accepted:
            self.exit()
            return
        self._disclaimer.record()
        self._disclaimer_pending = False
        self._first_load()

    def _settings_complete(self) -> bool:
        """True, wenn alle fuer das Generieren noetigen Settings gesetzt sind."""
        return bool(self._settings.jira_host) and bool(self._settings.jira_token) and bool(self._settings.email)

    def _tick_attention(self) -> None:
        """Schaltet die Highlight-Klasse auf der jeweils naechsten Aktion an/aus."""
        # Nur noch ein Ziel: fehlende Zugangsdaten. Frueher blinkte danach
        # "g", weil der Stundenzettel ohne Tastendruck leer blieb - seit er
        # von selbst laedt, gibt es dafuer nichts mehr anzustossen.
        target = "" if self._settings_complete() else "show_settings"

        # Nur bei vorhandenem Ziel blinken, sonst Highlight fest aus.
        self._attention_on = not self._attention_on if target else False
        for action in ("show_settings",):
            key = self._footer_key(action)
            if key is not None:
                key.set_class(action == target and self._attention_on, "-attention")

    def _footer_key(self, action: str) -> Widget | None:
        """Findet die Footer-Taste zu einer Aktion (oder None)."""
        with contextlib.suppress(Exception):
            for footer_key in self.query("FooterKey"):
                if getattr(footer_key, "action", "") == action:
                    return footer_key
        return None

    def watch_theme(self, theme_name: str) -> None:
        """Speichert das Theme bei Aenderung persistent."""
        if not hasattr(self, "_settings"):
            return
        if self._settings.theme == theme_name:
            return
        self._settings.theme = theme_name
        self._settings.save()
        self._log_theme()

    def action_keymap_overview(self) -> None:
        """Zeigt die aktuell geltende Tastenbelegung.

        Die Seite bekommt das fertige Ergebnis mit, nicht die Einstellungen -
        so zeigt sie zwangslaeufig das, was tatsaechlich gebunden ist.
        """
        self.push_screen(
            KeymapScreen(
                keymap.resolve(self._settings),
                keymap.style_from_settings(self._settings),
                self.vim_navigation,
            )
        )

    def _log_keymap_problems(self) -> None:
        """Meldet, was beim Zusammenbau der Tastenbelegung auffiel.

        Typische Faelle: eine eigene Belegung nennt eine Aktion, die es nicht
        gibt, oder die Vim-Navigation verdeckt eine Aktion der Anwendung. Beides
        waere sonst unsichtbar - die Taste tut dann einfach nichts.
        """
        for problem in self._keymap_problems:
            self._write_log(f"[!] {problem.message}")

    def _log_theme(self) -> None:
        """Schreibt das aktive Theme ins Log.

        Textual zeigt nirgends an, welches Theme gerade laeuft - nach einem
        Neustart weiss man also nicht, was man vor sich hat. Der technische
        Name steht mit dabei, weil genau der in den Einstellungen und in der
        Befehlspalette auftaucht.
        """
        with contextlib.suppress(Exception):
            from textual_themes import THEME_DISPLAY_NAMES

            name = self.theme or ""
            anzeige = THEME_DISPLAY_NAMES.get(name, name)
            beschriftung = f"{anzeige} ({name})" if anzeige != name else name
            self._write_log(t("log.theme_active", name=beschriftung))
            if self._discarded_theme:
                self._write_log(t("log.theme_unknown", name=self._discarded_theme))
                self._discarded_theme = ""

    def action_cycle_theme(self) -> None:
        """Wechselt zum naechsten registrierten Theme (alphabetisch sortiert)."""
        names = sorted(self.available_themes.keys())
        if not names:
            return
        try:
            idx = names.index(self.theme)
        except ValueError:
            idx = -1
        next_theme = names[(idx + 1) % len(names)]
        self.theme = next_theme
        # Toast mit Anzeigename (falls vorhanden) - sonst Slug. Persistenz
        # uebernimmt watch_theme.
        display = THEME_DISPLAY_NAMES.get(next_theme, next_theme)
        self.notify(t("notify.theme", name=display))

    def action_refresh(self) -> None:
        """F5: aktualisiert die sichtbare Ansicht UND immer den Stundenzettel.

        Der Stundenzettel ist der Zweck der Anwendung - er darf nie alt sein,
        nur weil gerade eine Ticketliste im Vordergrund stand. Frueher lud F5
        ausschliesslich die aktive Ansicht: wer in "Meine Tickets" aktualisiert
        hatte und danach auf den Stundenzettel wechselte, musste dort ein
        zweites Mal F5 druecken.

        Die uebrigen Ansichten werden nur als veraltet vermerkt und laden beim
        naechsten Hinwechseln von selbst nach. Sie sofort mitzuziehen waere
        teuer und meist umsonst - ein Abruf kostet Minuten, und "Mein Team"
        fragt dabei eine fremde Person ab.

        Die Jahresansicht bleibt aussen vor, solange sie nicht selbst im
        Vordergrund steht: zwoelf Monatsabrufe sind der teuerste Vorgang
        ueberhaupt. Auch sie laedt beim naechsten Hinwechseln neu.

        Jeder Abruf erzwingt frische Daten: der Cache wird ueberschrieben,
        damit nachtraeglich in Jira eingetragene Stunden sofort erscheinen -
        auch fuer einen bereits abgeschlossenen Monat. Genau dafuer gab es
        frueher die g-Taste.
        """
        aktiv = self._active_tab()
        mode = self._board_mode()
        # Ein noch wartender Monatswechsel wuerde den frischen Abruf abbrechen
        # und durch einen aus dem Cache ersetzen.
        if self._month_timer is not None:
            self._month_timer.stop()
            self._month_timer = None

        # Alles, was jetzt nicht abgerufen wird, gilt als veraltet.
        for anderer in _BOARD_TABS.values():
            if anderer != mode:
                self._board_loaded[anderer] = False
        if aktiv != "tab-year":
            self._invalidate_year()
        if aktiv != "tab-new":
            self._new_loaded = False

        if aktiv == "tab-year":
            if not self._settings_complete():
                self._year_panel().show_message(t("board.needs_settings"))
            else:
                self._load_year(force_refresh=True)
        elif mode is not None:
            self._reload_board(mode)
        elif aktiv == "tab-new":
            self._new_loaded = False
            self._ensure_new()

        # Der Stundenzettel immer. Steht er nicht im Vordergrund, laeuft der
        # Abruf im Hintergrund und laesst die sichtbare Anzeige in Ruhe.
        self._generate(force_refresh=True, background=aktiv not in _TIMESHEET_TABS)

    @work(exclusive=True)
    async def _generate(self, force_refresh: bool = False, background: bool = False) -> None:
        """Generiert den Stundenzettel aus Jira.

        force_refresh=True umgeht den Cache und ruft immer frisch ab. Bei der
        Monats-Navigation (Pfeile) ist es False - dort darf der Cache fuer
        schnelles Blaettern genutzt werden.

        background=True heisst: der Stundenzettel steht gerade NICHT im
        Vordergrund (F5 auf einem Ticket-Reiter). Dann bleiben zwei Dinge
        unangetastet, die dem Anwender sonst unter den Haenden wegzucken
        wuerden - die Kennzahlen-Leiste, die dort die Zahlen der sichtbaren
        Ansicht traegt, und die Anonymisierung, die er fuer genau diese
        Ansicht eingeschaltet hat.

        KEIN Guard auf self._generating: exclusive=True bricht den laufenden
        Worker bereits ab, der Abbruch wirkt aber erst verzoegert (asyncio
        markiert den Task nur). Ein Guard wuerde deshalb den NEUEN Lauf
        verwerfen, waehrend der alte noch aufraeumt - Ergebnis: Abruf
        abgebrochen, kein neuer gestartet, Flag bleibt haengen. Das Flag dient
        nur noch der Oberflaeche und wird ueber einen Laufzaehler gepflegt.
        """
        if not self._settings.jira_host:
            self.notify(t("notify.host_not_set", shortcut=self._key_hint("show_settings")), severity="error")
            return

        if not self._settings.jira_token:
            self.notify(t("notify.token_not_set", shortcut=self._key_hint("show_settings")), severity="error")
            return

        if not self._settings.email:
            self.notify(t("notify.email_not_set", shortcut=self._key_hint("show_settings")), severity="error")
            return

        # Laufzaehler hochzaehlen: nur der juengste Lauf darf das Flag am Ende
        # zuruecksetzen. Ein abgebrochener Vorgaenger raeumt sonst hinter dem
        # gerade gestarteten Nachfolger auf und die Oberflaeche zeigt "fertig",
        # obwohl noch abgerufen wird.
        self._generate_run += 1
        run_id = self._generate_run
        self._generating = True
        # Die Anonymisierung bleibt, wie sie ist. Bis v1.29 schaltete ein
        # Abruf sie ab - auf einem Ticket-Reiter blieb die Ansicht zensiert
        # gezeichnet, und der naechste Screenshot zeigte echte Werte.
        #
        # Zeitraum einmal lesen und festhalten: wer waehrend des Abrufs
        # blaettert, aendert das Panel sofort. Die Dezember-Buchungen wurden
        # dann gegen den November-Cache abgeglichen und haben ihn beschaedigt.
        config = self.query_one("#config-panel", ConfigPanel)
        date_from, date_to = config.date_from, config.date_to
        source = self._fetch_key(date_from, date_to)
        table = self.query_one("#timesheet-table", TimesheetTable)
        summary = self.query_one("#summary-panel", SummaryPanel)

        cal = self.query_one("#calendar-view", CalendarView)

        # Steht derselbe Zeitraum schon da, bleibt er bis zum neuen Ergebnis
        # stehen. Sonst muss der alte Monat weg, auch aus dem Speicher: Export
        # und Zensur griffen sonst noch auf ihn zu.
        same_period = self._timesheet is not None and self._fetched is not None and self._fetched[0] == source
        if not same_period:
            self._timesheet = None
            self._missing_days = []
            table.clear_table()
            cal.clear_calendar()
            self.refresh_bindings()
        if not background and not same_period:
            # Im Hintergrund zeigt die Leiste die Zahlen der sichtbaren
            # Ansicht - sie zu leeren saehe dort wie ein Datenverlust aus.
            summary.clear()

        start_time = time.monotonic()
        self._write_log("")
        self._write_log(
            t(
                "log.start_fetch",
                date_from=f"{date_from:%d.%m.%Y}",
                date_to=f"{date_to:%d.%m.%Y}",
            )
        )

        try:
            client = JiraClient(
                host=self._settings.jira_host,
                email=self._settings.email,
                token=self._settings.jira_token,
                budget_field=self._settings.budget_field,
                legacy=self._settings.use_legacy_api,
                proxy=self._settings.proxy_url,
                tls=self.tls_settings,
                on_log=self._write_log,
            )

            m_year = date_from.year
            m_month = date_from.month

            if not force_refresh and self._fetched is not None and self._fetched[0] == source:
                entries = list(self._fetched[1])
            elif not force_refresh and CacheService.has_cache(m_year, m_month, self._settings.cache_key):
                entries = CacheService.load(m_year, m_month, self._settings.cache_key)
                self._write_log(t("log.from_cache"))
            else:
                entries = await client.get_worklogs(
                    date_from=date_from,
                    date_to=date_to,
                )
                # Abgleichen statt ueberschreiben: Buchungen auf Tickets, die
                # Jira inzwischen archiviert hat, bleiben aus dem Cache erhalten.
                entries = await self._reconcile_with_cache(client, entries, date_from, date_to)
            self._fetched = (source, list(entries))

            # Manuelle Zeiten NACH dem Cache dazumischen - sie duerfen nie in
            # den Jira-Cache geraten, sonst wuerden sie beim naechsten Abgleich
            # ueberschrieben bzw. beim Refresh doppelt gezaehlt.
            developer = entries[0].author if entries else self._settings.email
            manual = self._manual_entries.worklogs_between(
                date_from,
                date_to,
                author=developer,
            )
            if manual:
                entries = entries + manual
                self._write_log(t("log.manual_merged", count=len(manual)))

            self._timesheet = TimesheetService.build_timesheet(
                entries=entries,
                developer=developer,
                email=self._settings.email,
                date_from=date_from,
                date_to=date_to,
            )
            # Buchungsart eintragen, solange die echten Ticketnummern da sind -
            # die Zensur fuer Screenshots ersetzt sie spaeter.
            self._booking_resolver().assign(self._timesheet.days)

            holiday_svc = HolidayService(self._settings.federal_state)
            worked_dates = {e.date for e in entries}
            missing_days = visible_missing_days(
                holiday_svc.get_missing_workdays(date_from, date_to, worked_dates),
                date.today(),
            )
            target_workdays = holiday_svc.count_workdays(date_from, date_to)
            target_hours = target_workdays * self._settings.hours_per_day

            self._missing_days = missing_days
            holidays_in_range = holiday_svc.get_holidays_in_range(date_from, date_to)
            self._holidays = set(holidays_in_range)

            # Ist die Zensur an, gehen die zensierten Daten in die Anzeige - die echten bleiben
            # in self._timesheet, wie beim Umschalten mit "a".
            anzeige = self._timesheet
            if self._anonymized:
                from ticketprofiler_tui.services.anonymizer import anonymize_timesheet

                anzeige = anonymize_timesheet(self._timesheet)
            table.load_timesheet(anzeige, missing_days=missing_days)
            cal.load_timesheet(
                anzeige,
                missing_days=missing_days,
                holidays=self._holidays,
            )
            # Neue Buchungen verkleinern den Rest - die Planung neu rechnen.
            if self._forecast_plan is not None:
                self._apply_forecast()
            summary.update_timesheet(
                self._timesheet,
                target_hours=target_hours,
                hourly_rate=self._settings.hourly_rate,
                vat_rate=self._settings.vat_rate,
                categories=self._settings.booking_categories,
                anonymized=self._anonymized,
            )
            if background:
                # update_timesheet hinterlegt die Zahlen UND zeigt sie an.
                # Hinterlegen ist gewollt (der Wechsel auf den Stundenzettel
                # soll sie finden), Anzeigen nicht - die Leiste gehoert der
                # Ansicht, die gerade zu sehen ist.
                self._restore_summary()

            if holidays_in_range:
                names = ", ".join(f"{d:%d.%m.} {n}" for d, n in holidays_in_range.items())
                self._write_log(t("log.holidays", state=self._settings.federal_state, names=names))

            # Em-Dash-Marker: Luecke vs. Feiertag - sprachneutral.
            gap_count = sum(1 for _, reason in missing_days if "—" in reason)
            if gap_count > 0:
                self._write_log(t("log.gaps", count=gap_count))

            elapsed = time.monotonic() - start_time
            self._write_log(
                t(
                    "log.done",
                    seconds=format_number(elapsed, 1),
                    days=self._timesheet.working_days,
                    hours=format_number(self._timesheet.total_hours, 2),
                    target=format_number(target_hours, 0),
                )
            )

            self._settings.last_date_from = date_from.isoformat()
            self._settings.last_date_to = date_to.isoformat()
            self._settings.save()

        except asyncio.CancelledError:
            # Monatswechsel waehrend des Abrufs: exclusive=True bricht diesen
            # Lauf ab. CancelledError erbt von BaseException und liefe an den
            # except-Zweigen unten vorbei - ohne diesen Block reisst das Log
            # mitten im Abruf ab und niemand weiss warum. Weiterreichen ist
            # Pflicht, sonst haelt Textual den Worker faelschlich fuer beendet.
            self._write_log(t("log.aborted"))
            raise
        except JiraClientError as exc:
            self._write_log(t("log.error", error=escape(str(exc))))
            self.notify(str(exc), severity="error")
        except Exception as exc:
            self._write_log(t("log.unexpected_error", error=escape(str(exc))))
            self.notify(t("notify.error", error=exc), severity="error")
        finally:
            # Nur der juengste Lauf raeumt auf - ein abgebrochener Vorgaenger
            # darf den Zustand des laufenden Nachfolgers nicht ueberschreiben.
            if run_id == self._generate_run:
                self._generating = False
                self.refresh_bindings()

    def _fetch_key(self, date_from: date, date_to: date) -> tuple[object, ...]:
        """Alles, wovon ein Abruf abhaengt - nur bei Gleichheit gelten geholte Buchungen weiter."""
        settings = self._settings
        return (
            date_from,
            date_to,
            settings.profile_id,
            settings.jira_host,
            settings.email,
            settings.use_legacy_api,
            settings.budget_field,
        )

    def action_ticket_report(self) -> None:
        """Oeffnet die Ticket-Analyse.

        Der Screen fragt nur das Ticket ab - Abruf und Speichern laufen
        danach hier, damit der vorhandene Speichern-Dialog wiederverwendet
        werden kann.
        """
        from ticketprofiler_tui.screens.ticket_analysis_screen import TicketAnalysisScreen

        if not self._settings.jira_host or not self._settings.jira_token:
            self.notify(t("ticket_report.settings_missing"), severity="warning")
            return
        self.push_screen(TicketAnalysisScreen(), callback=self._on_ticket_chosen)

    def _on_ticket_chosen(self, key: str | None) -> None:
        """Startet den Abruf, sobald ein Ticket gewaehlt wurde."""
        if key:
            self._fetch_ticket_report(key)

    @work(exclusive=True, group="ticket-report")
    async def _fetch_ticket_report(self, key: str) -> None:
        """Holt die Ticketdaten und fragt danach nach dem Speicherort."""
        from ticketprofiler_tui.services.jira_client import JiraClient, JiraClientError

        self._write_log(t("ticket_report.progress_fetch", ticket=key))
        client = JiraClient(
            host=self._settings.jira_host,
            email=self._settings.email,
            token=self._settings.jira_token,
            legacy=self._settings.use_legacy_api,
            proxy=self._settings.proxy_url,
            tls=self.tls_settings,
            on_log=self._write_log,
        )
        try:
            data = await client.get_ticket_lifecycle(key)
        except JiraClientError as exc:
            self._write_log(f"[red]{escape(str(exc))}[/red]")
            self.notify(str(exc), severity="error")
            return
        except Exception as exc:  # noqa: BLE001 - ohne Netz soll eine Meldung kommen, kein Absturzdialog
            self._write_log(t("log.error", error=escape(f"{type(exc).__name__}: {exc}")))
            self.notify(t("notify.error", error=exc), severity="error")
            return

        # Titel der nur im Text erwaehnten Tickets nachreichen - ein Aufruf
        # fuer alle, damit die Karten nicht nur den Key zeigen.
        from ticketprofiler_tui.services.ticket_report import lifecycle as _lifecycle

        leben = _lifecycle.from_raw(data.issue, data.changelog, data.comments)
        offen = [key for key in leben.mentioned if key not in leben.titles]
        if offen:
            data.titles = await client.get_ticket_summaries(offen)

        self._ticket_data = data
        self._open_save_dialog(
            f"{data.key or key}.html",
            (t("ticket_report.filter_html"), lambda p: p.suffix.lower() == ".html"),
            self._do_write_ticket_report,
        )

    def _do_write_ticket_report(self, target: Path | None) -> None:
        """Callback des Speichern-Dialogs: schreibt den Bericht."""
        data = self._ticket_data
        self._ticket_data = None
        if target is None or data is None:
            return

        from ticketprofiler_tui.services.ticket_report import build_report, write_report

        try:
            with use_language(self._settings.export_language):
                report = build_report(
                    data.issue,
                    data.changelog,
                    data.comments,
                    f"{self._settings.jira_host.rstrip('/')}/browse",
                    titles=data.titles,
                )
                path = write_report(report, target)
        except Exception as exc:  # noqa: BLE001 - der Lauf darf nie unbemerkt scheitern
            self._write_log(t("log.error", error=escape(f"{type(exc).__name__}: {exc}")))
            self.notify(f"{type(exc).__name__}: {exc}", severity="error")
            return

        self._last_export_dir = str(path.parent)
        self._write_log(t("ticket_report.written", path=self.link_markup(str(path), str(path))))
        self.notify(t("ticket_report.done", ticket=report.key))
        # Der Bericht ist zum Ansehen da - also gleich aufmachen.
        with contextlib.suppress(Exception):
            webbrowser.open(path.resolve().as_uri())

    def action_export(self) -> None:
        """Oeffnet den Speichern-Dialog. Das Format waehlt der Anwender dort.

        Frueher lagen Excel und PDF auf zwei Tasten, die denselben Dialog
        oeffneten. Das Format gehoert in den Dialog, nicht in die Taste - so
        kommen JSON und Markdown ohne weitere Tastenkuerzel dazu.
        """
        from ticketprofiler_tui.screens.export_save_screen import ExportSaveScreen
        from ticketprofiler_tui.services.exporters import suggested_filename

        if self._timesheet is None:
            self.notify(t("notify.generate_first", shortcut=self._key_hint("refresh")), severity="warning")
            return

        with use_language(self._settings.export_language):
            default_file = suggested_filename(DEFAULT_FORMAT, self._timesheet)
        self.push_screen(
            ExportSaveScreen(
                location=self._save_dialog_location(),
                default_file=default_file,
                start_format=DEFAULT_FORMAT,
            ),
            callback=self._do_export,
        )

    def _save_dialog_location(self) -> str:
        """Das Verzeichnis, in dem der Speichern-Dialog aufgeht.

        Der Reihe nach: das zuletzt genutzte Ziel, der Schreibtisch, das
        Heimatverzeichnis. Geprueft wird jedes Mal, ob es den Pfad wirklich
        gibt - `textual_fspicker` geht bei einem nicht vorhandenen
        Startverzeichnis mit einem Fehlerbildschirm hoch, und der Anwender
        sieht statt des Dialogs einen Absturz.

        Aufgefallen auf dem Linux-Runner der CI: dort gibt es kein
        Verzeichnis "Desktop", und genau darauf stand die Vorbelegung fest.
        Auf Windows faellt das nie auf.

        Returns:
            Ein Verzeichnis, das existiert.
        """
        kandidaten = (self._last_export_dir, str(Path.home() / "Desktop"), str(Path.home()))
        for kandidat in kandidaten:
            if kandidat and Path(kandidat).is_dir():
                return kandidat
        return str(Path.cwd())

    def _open_save_dialog(
        self,
        suggested_name: str,
        file_filter: tuple[str, Callable[[Path], bool]],
        callback: Callable[[Path | None], None],
    ) -> None:
        """Zeigt den File-Save-Dialog (textual-fspicker) und ruft ``callback`` mit dem Pfad."""
        from textual_fspicker import FileSave, Filters

        self.push_screen(
            FileSave(
                location=self._save_dialog_location(),
                title=t("save_dialog.title"),
                save_button=t("save_dialog.save_button"),
                cancel_button=t("save_dialog.cancel_button"),
                default_file=suggested_name,
                filters=Filters(
                    file_filter,
                    (t("save_dialog.filter_all"), lambda p: True),
                ),
            ),
            callback=callback,
        )

    def _export_context(self) -> tuple[list[tuple[date, str]], float]:
        """Berechnet fehlende Arbeitstage und Soll-Stunden fuer den Export."""
        holiday_svc = HolidayService(self._settings.federal_state)
        assert self._timesheet is not None
        # Der Zeitraum des Stundenzettels, nicht der aus dem Kopf: dort kann
        # schon der naechste Monat stehen.
        first, last = self._timesheet.date_from, self._timesheet.date_to
        worked_dates = {e.date for e in self._timesheet.all_entries}
        missing = holiday_svc.get_missing_workdays(first, last, worked_dates)
        target_wd = holiday_svc.count_workdays(first, last)
        target_h = target_wd * self._settings.hours_per_day
        export_target_h = target_h if self._settings.show_target_hours_in_export else 0.0
        return missing, export_target_h

    def _do_export(self, target: Path | None) -> None:
        """Callback des Speichern-Dialogs: schreibt die Datei im gewaehlten Format.

        Das Format steht in der Endung des Pfades - der Dialog sorgt dafuer,
        dass sie stimmt (siehe `ExportSaveScreen`).

        Args:
            target: Der gewaehlte Pfad, oder None beim Abbrechen.
        """
        if target is None or self._timesheet is None:
            return

        export_format = format_for_path(target) or DEFAULT_FORMAT
        name = t(export_format.name_key)
        try:
            from ticketprofiler_tui.services.exporters import build_exporter

            with use_language(self._settings.export_language):
                missing, export_target_h = self._export_context()
                path = build_exporter(export_format, self._settings).export(
                    self._timesheet,
                    missing_days=missing,
                    target_hours=export_target_h,
                    output_path=str(target),
                )
            self._last_export_dir = str(target.parent)
            self._write_log(t("log.export_saved", format=name, link=self.link_markup(path, path)))
            self.notify(t("notify.export_saved", format=name, path=path))
        except Exception as exc:
            self._write_log(t("log.export_error", format=name, error=escape(str(exc))))
            self.notify(t("notify.export_error", error=exc), severity="error")

    def action_profiles(self) -> None:
        """Oeffnet die Liste der Jira-Zugaenge."""
        if self._anonymized:
            # Die Liste besteht nur aus Kunden- und Rechnernamen.
            self.notify(t("profiles.not_anonymized"), severity="warning")
            return
        self.push_screen(
            ProfilesScreen(profile_names(self._settings), self._settings.profile_id),
            callback=self._on_profile_chosen,
        )

    def _on_profile_chosen(self, choice: ProfileChoice | None) -> None:
        """Fuehrt aus, was im Dialog der Zugaenge gewaehlt wurde."""
        if choice is None:
            return
        settings = self._settings
        if choice.action is ProfileAction.RENAME:
            rename_profile(settings, choice.profile_id, choice.name)
            settings.save()
            self._show_profile_name()
        elif choice.action is ProfileAction.REMOVE:
            name = dict(profile_names(settings)).get(choice.profile_id, "")
            self.push_screen(
                ConfirmScreen(
                    t("confirm.remove_profile", name=name),
                    title=t("confirm.remove_profile_title"),
                    ok_label=t("profiles.remove"),
                ),
                callback=lambda confirmed: self._remove_profile(choice.profile_id) if confirmed else None,
            )
        elif choice.action is ProfileAction.ADD:
            self._switch_profile(add_profile(settings, choice.name))
            self.action_show_settings()
        else:
            self._switch_profile(choice.profile_id)

    def _remove_profile(self, profile_id: str) -> None:
        """Entfernt einen Zugang samt Token. Cache und manuelle Zeiten bleiben liegen."""
        if remove_profile(self._settings, profile_id):
            self._settings.forget_secrets(profile_id)
            self._settings.save()

    def _switch_profile(self, profile_id: str) -> None:
        """Wechselt den Zugang und raeumt alles weg, was vom alten geladen ist."""
        # Zuerst: ein laufender Jahresabruf schriebe seine Monate sonst in den
        # Cache des neuen Zugangs.
        self.workers.cancel_all()
        if self._month_timer is not None:
            self._month_timer.stop()
            self._month_timer = None
        if not switch_profile(self._settings, profile_id):
            return
        self._settings.save()
        self._manual_entries.profile = self._settings.profile_id
        self._timesheet = None
        self._missing_days = []
        self._fetched = None
        self._team_guest = None
        self._real_new = None
        self._new_loaded = False
        self.query_one("#timesheet-table", TimesheetTable).clear_table()
        self.query_one("#calendar-view", CalendarView).clear_calendar()
        self.query_one("#summary-panel", SummaryPanel).clear()
        for widget in (
            self.query_one("#timesheet-table", TimesheetTable),
            self.query_one("#calendar-view", CalendarView),
        ):
            widget.set_work_context(self._settings.hours_per_day, self._settings.jira_host)
        self._board_widget(MODE_TEAM).clear_guest()
        self._board_widget(MODE_TEAM).set_members(self._member_names())
        self._new_panel().set_members(self._member_names())
        self._new_panel().show_message(t("board.loading"))
        self._apply_manual_marking()
        self._invalidate_year()
        self._year_panel().show_message("")
        self._show_profile_name()
        self.query_one("#config-panel", ConfigPanel).refresh_display()
        self._write_log(t("log.profile_switched", name=escape(active_name(self._settings))))
        self._invalidate_boards()
        self.refresh_bindings()
        if not self._settings_complete():
            return
        self._generate(force_refresh=False, background=self._active_tab() not in _TIMESHEET_TABS)
        if self._active_tab() == "tab-year":
            self._ensure_year()
        elif self._active_tab() == "tab-new":
            self._ensure_new()

    def _show_profile_name(self) -> None:
        """Nennt den aktiven Zugang im Kopf, sobald es mehr als einen gibt."""
        name = active_name(self._settings) if self._settings.profiles and not self._anonymized else ""
        self.query_one("#config-panel", ConfigPanel).set_profile_name(name)

    def action_show_settings(self) -> None:
        """Oeffnet den Settings-Dialog."""
        from ticketprofiler_tui.screens.settings_screen import SettingsScreen

        self._settings_snapshot = copy.deepcopy(self._settings.to_dict())
        self.push_screen(
            SettingsScreen(self._settings.to_dict(), lang=current_language()),
            callback=self._on_settings_closed,
        )

    def _on_settings_closed(self, new_settings: dict[str, object] | None) -> None:
        """Callback nach Schliessen des Settings-Dialogs."""
        if new_settings is None:
            return

        # Vorher merken: aendert sich die Zuordnung der Ticket-Ansichten,
        # muessen die geladenen Boards weg. Sie zeigen sonst Gruppen und
        # Merkmale nach der alten Regel - falsch, ohne dass man es sieht.
        board_before = self._board_fingerprint()
        year_before = self._year_fingerprint()
        booking_before = self._booking_fingerprint()
        month_before = self._month_fingerprint()

        # Nur uebernehmen, was im Dialog geaendert wurde. Er liefert alle Werte
        # zurueck, auch die beim Oeffnen gelesenen - ein Abruf, der inzwischen
        # den Zeitraum gespeichert hat, wuerde sonst zurueckgedreht.
        opened = self._settings_snapshot
        self._settings_snapshot = {}
        for key, value in new_settings.items():
            if not hasattr(self._settings, key):
                continue
            if key in opened and opened[key] == value:
                continue
            # Der Dialog liefert Spalten als Dicts zurueck (JSON-Form) und die
            # Farbe als Rohtext - beides hier in die typisierte Form bringen.
            if key == "export_columns":
                self._settings.export_columns = parse_columns(value)
            elif key == "booking_categories":
                self._settings.booking_categories = parse_categories(value)
            elif key == "ticket_categories":
                self._settings.ticket_categories = parse_ticket_categories(value)
            elif key == "manual_entry_color":
                self._settings.manual_entry_color = normalize_color(str(value))
            else:
                setattr(self._settings, key, value)
        self._settings.save()

        config = self.query_one("#config-panel", ConfigPanel)
        config.refresh_display()
        self._apply_manual_marking()
        if self._month_fingerprint() != month_before:
            # Host und Soll stecken fest in den Widgets, Betraege in der Leiste.
            for widget in (
                self.query_one("#timesheet-table", TimesheetTable),
                self.query_one("#calendar-view", CalendarView),
            ):
                widget.set_work_context(self._settings.hours_per_day, self._settings.jira_host)
            if self._settings_complete():
                self._generate(force_refresh=False, background=self._active_tab() not in _TIMESHEET_TABS)
        if self._booking_fingerprint() != booking_before:
            self._apply_booking_categories()
        # Erst die Merkliste ins Widget, dann pruefen: _invalidate_boards
        # loest den Neu-Abruf aus und braucht die gewaehlte Person.
        with contextlib.suppress(Exception):
            self._board_widget(MODE_TEAM).set_members(self._member_names())
        with contextlib.suppress(Exception):
            panel = self._new_panel()
            panel.set_members(self._member_names())
            panel.set_workday_check(HolidayService(self._settings.federal_state).is_workday)
        # Die Merkliste kann sich geaendert haben - beim naechsten Blick neu holen.
        self._new_loaded = False
        if self._active_tab() == "tab-new":
            self._ensure_new()
        self._adopt_guest_from_roster()
        if self._board_fingerprint() != board_before:
            self._invalidate_boards()
        if self._year_fingerprint() != year_before:
            self._invalidate_year()
            # Nur nachladen, wenn der Reiter offen ist - sonst holt ihn der
            # naechste Blick, wie beim ersten Mal auch.
            if self._active_tab() == "tab-year":
                self._ensure_year()

    def _month_fingerprint(self) -> tuple[object, ...]:
        """Alle Werte, die den angezeigten Monat beeinflussen."""
        settings = self._settings
        return (
            settings.jira_host,
            settings.jira_token,
            settings.email,
            settings.use_legacy_api,
            settings.budget_field,
            settings.hours_per_day,
            settings.federal_state,
            settings.hourly_rate,
            settings.vat_rate,
        )

    def _year_fingerprint(self) -> tuple[object, ...]:
        """Alle Werte, die den Inhalt der Jahresansicht beeinflussen.

        Auch die reinen Anzeige-Groessen gehoeren dazu: Sollstunden und
        Arbeitstage je Monat entstehen beim Laden, nicht beim Zeichnen.
        """
        settings = self._settings
        return (
            settings.year,
            settings.jira_host,
            settings.email,
            settings.use_legacy_api,
            settings.hours_per_day,
            settings.federal_state,
            settings.vacation_days,
            settings.hourly_rate,
            self._booking_fingerprint(),
            settings.vat_rate,
            settings.max_yearly_hours,
        )

    def _board_fingerprint(self) -> tuple[object, ...]:
        """Alle Werte, die das Ergebnis der Ticket-Ansichten beeinflussen.

        Returns:
            Ein Vergleichswert. Aendert er sich, ist ein geladenes Board
            veraltet und muss neu geholt werden.
        """
        settings = self._settings
        return (
            tuple(settings.board_active_status),
            tuple(settings.board_backlog_status),
            tuple(settings.board_handback_status),
            tuple(settings.board_acceptance_status),
            tuple(settings.board_closing_status),
            tuple(settings.board_done_status),
            tuple(settings.board_priorities),
            settings.board_window_days,
            settings.board_stale_days,
            settings.board_threshold_active,
            settings.board_threshold_acceptance,
            settings.board_threshold_closing,
            settings.jira_host,
            settings.email,
            settings.use_legacy_api,
            # Die Merkliste gehoert dazu: wer eine Person hinzufuegt oder
            # entfernt, aendert damit den Inhalt der Ansicht "Mein Team".
            tuple(
                (
                    str(member.get("display_name", "")),
                    tuple(str(value) for value in (member.get("account_ids") or [])),  # type: ignore[attr-defined]
                )
                for member in settings.team_members
            ),
        )

    def _booking_resolver(self) -> BookingResolver:
        """Zuordnung der Buchungsarten nach den aktuellen Einstellungen."""
        return BookingResolver(self._settings.booking_categories, self._settings.ticket_categories)

    def _booking_fingerprint(self) -> tuple[object, ...]:
        """Alles, was die Buchungsart eines Eintrags oder ihre Anzeige bestimmt."""
        return (
            tuple(self._settings.booking_categories),
            tuple(sorted(self._settings.ticket_categories.items())),
        )

    def _apply_booking_categories(self) -> None:
        """Ordnet den geladenen Monat neu zu und zeichnet Tabelle, Kalender und Leiste neu.

        Laeuft beim Start und nach einer Aenderung der Buchungsarten oder der
        Ticket-Zuordnung. Ohne geladenen Monat werden nur die Arten an die
        Widgets gegeben.
        """
        categories = self._settings.booking_categories
        resolver = self._booking_resolver()
        for ticket, key in resolver.unknown_assignments().items():
            self._write_log(t("log.booking_unknown", ticket=ticket, category=key))
        with contextlib.suppress(Exception):
            self.query_one("#summary-panel", SummaryPanel).set_categories(categories)
        if self._timesheet is not None:
            resolver.assign(self._timesheet.days)
            # Die Widgets halten im Screenshot-Modus eine zensierte Kopie - die
            # traegt noch die alte Zuordnung und wird deshalb neu gebaut.
            self._reload_month_views()
        with contextlib.suppress(Exception):
            self.query_one("#timesheet-table", TimesheetTable).set_categories(categories)
        with contextlib.suppress(Exception):
            self.query_one("#calendar-view", CalendarView).set_categories(categories)
        self._restore_summary()

    def _reload_month_views(self) -> None:
        """Gibt den geladenen Monat erneut an Tabelle und Kalender, zensiert falls noetig."""
        if self._timesheet is None:
            return
        anzeige = self._timesheet
        if self._anonymized:
            from ticketprofiler_tui.services.anonymizer import anonymize_timesheet

            anzeige = anonymize_timesheet(self._timesheet)
        with contextlib.suppress(Exception):
            self.query_one("#timesheet-table", TimesheetTable).load_timesheet(anzeige, missing_days=self._missing_days)
        with contextlib.suppress(Exception):
            self.query_one("#calendar-view", CalendarView).load_timesheet(
                anzeige, missing_days=self._missing_days, holidays=self._holidays
            )

    def _apply_manual_marking(self) -> None:
        """Uebernimmt geaenderte Anzeige-Einstellungen in Tabelle und Kennzahlen."""
        with contextlib.suppress(Exception):
            table = self.query_one("#timesheet-table", TimesheetTable)
            table.set_manual_marking(
                self._settings.mark_manual_entries,
                self._settings.manual_entry_color,
            )
            table.set_default_customer(self._settings.default_customer)
            table.set_columns(self._settings.export_columns)
        with contextlib.suppress(Exception):
            self.query_one("#summary-panel", SummaryPanel).set_manual_marking(
                self._settings.mark_manual_entries,
                self._settings.manual_entry_color,
            )
        with contextlib.suppress(Exception):
            self._year_panel().set_manual_marking(
                self._settings.mark_manual_entries,
                self._settings.manual_entry_color,
            )

    def action_copy_log(self) -> None:
        """Kopiert den Log-Inhalt in die Zwischenablage."""
        self.query_one("#log-panel", LogPanel).copy_log()

    def action_show_about(self) -> None:
        """Zeigt den About-Dialog an."""
        self.push_screen(
            AboutScreen(
                app_name="TicketProfiler",
                version=__version__,
                author=__author__,
                release=__year__,
                description=t("about.description"),
                lang=current_language(),
                license="Apache 2.0",
                url=_REPO_URL,
            )
        )

    def on_timesheet_table_entry_selected(self, event: TimesheetTable.EntrySelected) -> None:
        """Enter auf einer Zeile: Details, auf einer Zeile ohne Buchung die Erfassung."""
        if event.entry is None:
            self.action_manual_entry()
            return
        self._show_entry_details(event.entry)

    def action_show_details(self) -> None:
        """Zeigt Details der aktuell markierten Zeile."""
        # Im Kalender gibt es keine markierbare Ticket-Zeile - Aktion ist dort
        # ueber check_action deaktiviert, hier zur Sicherheit nochmal abfangen.
        if self._active_tab() == "tab-calendar":
            return
        # Ohne geladenen Stundenzettel gibt es keine Zeile - gleicher
        # Toast wie beim Export.
        if self._timesheet is None:
            self.notify(t("notify.generate_first", shortcut=self._key_hint("refresh")), severity="warning")
            return

        try:
            table_widget = self.query_one("#timesheet-table", TimesheetTable)
            self._show_entry_details(table_widget.current_entry())
        except Exception as exc:
            self._write_log(t("log.details_error", error=escape(str(exc))))

    # --- Manuelle Zeiterfassung -------------------------------------

    def action_manual_entry(self) -> None:
        """Legt einen manuellen Eintrag an bzw. bearbeitet den unter dem Cursor."""

        if self._active_tab() == "tab-calendar":
            return

        existing: ManualEntry | None = None
        default_date = self._config_panel_date_from()
        entry = self._cursor_entry()
        if entry is not None:
            default_date = entry.date
            if entry.manual and entry.manual_id > 0:
                existing = self._manual_entries.get(entry.manual_id)
        else:
            # Eine Luecken- oder Feiertagszeile traegt keinen Eintrag, aber ein Datum.
            with contextlib.suppress(Exception):
                default_date = self.query_one("#timesheet-table", TimesheetTable).current_date() or default_date

        self._open_manual_dialog(existing=existing, default_date=default_date)

    def _open_manual_dialog(self, existing: ManualEntry | None, default_date: date | None) -> None:
        """Oeffnet den Dialog fuer manuelle Zeiten."""
        from ticketprofiler_tui.screens.manual_entry_screen import ManualEntryScreen

        self.push_screen(
            ManualEntryScreen(
                entry=existing,
                default_date=default_date or self._config_panel_date_from(),
                default_customer=self._settings.default_customer,
                customers=self._customer_options(),
                categories=self._settings.booking_categories,
            ),
            callback=self._on_manual_entry_saved,
        )

    def _customer_options(self) -> list[str]:
        """Kundenliste aus den Einstellungen plus bereits benutzte Werte.

        So taucht ein Kunde, der irgendwann einmal erfasst wurde, weiter in der
        Auswahl auf - auch wenn er aus der Einstellungsliste geflogen ist.
        """
        options = [name for name in self._settings.customers if name]
        for name in [self._settings.default_customer, *self._manual_entries.distinct_customers()]:
            if name and name not in options:
                options.append(name)
        return options

    def _on_manual_entry_saved(self, result: ManualEntryResult | None) -> None:
        """Speichert das Ergebnis des Dialogs und laedt den Stundenzettel neu."""
        if result is None:
            return

        # Loeschen aus dem Dialog laeuft ueber dieselbe Rueckfrage wie ENTF.
        if result.delete:
            self._confirm_delete_manual(result.entry.entry_id, result.entry)
            return

        entry = result.entry
        if entry.entry_id > 0:
            saved = self._manual_entries.update(entry)
            message = t("log.manual_updated", ticket=entry.ticket or entry.summary)
        elif result.until is not None:
            days = self._manual_days(entry, result.until)
            if not days:
                self.notify(t("notify.manual_no_days"), severity="warning")
                return
            saved = bool(self._manual_entries.add_many([dataclasses.replace(entry, entry_date=day) for day in days]))
            message = t("log.manual_added_many", ticket=entry.ticket or entry.summary, count=len(days))
        else:
            saved = self._manual_entries.add(entry) > 0
            message = t("log.manual_added", ticket=entry.ticket or entry.summary)

        if not saved:
            self.notify(t("notify.manual_save_error"), severity="error")
            return

        self._write_log(escape(message))
        self.notify(message)
        self._reload_after_manual_change()

    def _manual_days(self, entry: ManualEntry, until: date) -> list[date]:
        """Die Tage einer Erfassung ueber mehrere Tage.

        Normale Arbeit nur an Arbeitstagen. Eine Buchungsart wie Rufbereitschaft
        zaehlt jeden Kalendertag, wie in der Planung.
        """
        calendar = HolidayService(self._settings.federal_state)
        span = (entry.entry_date + timedelta(days=offset) for offset in range((until - entry.entry_date).days + 1))
        return [day for day in span if entry.category or calendar.is_workday(day)]

    def _duplicate_manual(self, entry: WorklogEntry) -> None:
        """Oeffnet den Dialog mit einem vorhandenen Eintrag als Vorlage, am naechsten Arbeitstag."""
        template = self._manual_entries.get(entry.manual_id)
        if template is None:
            return
        calendar = HolidayService(self._settings.federal_state)
        day = template.entry_date + timedelta(days=1)
        while not calendar.is_workday(day):
            day += timedelta(days=1)
        self._open_manual_dialog(existing=dataclasses.replace(template, entry_id=0, entry_date=day), default_date=day)

    def action_duplicate_manual(self) -> None:
        """Dupliziert den manuellen Eintrag unter dem Cursor."""
        entry = self._cursor_entry()
        if entry is None or not entry.manual or entry.manual_id <= 0:
            self.notify(t("notify.manual_select_first"), severity="warning")
            return
        self._duplicate_manual(entry)

    def action_next_gap(self) -> None:
        """Springt zum naechsten Arbeitstag ohne Buchung, Enter erfasst dort."""
        if self.query_one("#timesheet-table", TimesheetTable).next_gap() is None:
            self.notify(t("notify.no_gap"))

    def action_delete_manual(self) -> None:
        """Fragt nach und loescht dann den manuellen Eintrag unter dem Cursor."""
        entry = self._cursor_entry()
        if entry is None or not entry.manual or entry.manual_id <= 0:
            self.notify(t("notify.manual_select_first"), severity="warning")
            return

        self._confirm_delete_manual(entry.manual_id, entry)

    def _confirm_delete_manual(self, entry_id: int, entry: WorklogEntry | ManualEntry) -> None:
        """Stellt die Rueckfrage vor dem Loeschen eines manuellen Eintrags.

        Args:
            entry_id:
                Id des zu loeschenden Datensatzes.
            entry:
                Der Eintrag - fuer die Beschriftung der Rueckfrage. Kann aus der
                Tabelle (WorklogEntry) oder aus dem Dialog (ManualEntry) kommen.
        """

        if entry_id <= 0:
            return
        when = entry.date if isinstance(entry, WorklogEntry) else entry.entry_date
        # Loeschen ist nicht umkehrbar - vorher nachfragen.
        self._pending_delete_id = entry_id
        self.push_screen(
            ConfirmScreen(
                t(
                    "confirm.delete_manual",
                    ticket=entry.ticket or entry.summary,
                    entry_date=f"{when:%d.%m.%Y}",
                    hours=format_number(entry.hours),
                )
            ),
            callback=self._on_delete_confirmed,
        )

    def _on_delete_confirmed(self, confirmed: bool | None) -> None:
        """Callback der Rueckfrage: loescht nur bei ausdruecklicher Zustimmung."""
        entry_id = self._pending_delete_id
        self._pending_delete_id = 0
        if not confirmed or entry_id <= 0:
            return

        entry = self._manual_entries.get(entry_id)
        if entry is None or not self._manual_entries.delete(entry_id):
            self.notify(t("notify.manual_delete_error"), severity="error")
            return

        message = t("log.manual_deleted", ticket=entry.ticket or entry.summary)
        self._write_log(escape(message))
        self.notify(message)
        self._reload_after_manual_change()

    def on_timesheet_table_row_right_clicked(self, event: TimesheetTable.RowRightClicked) -> None:
        """Oeffnet das Kontextmenue der Liste an der Mausposition."""
        entry = event.entry
        is_manual = entry is not None and entry.manual and entry.manual_id > 0
        has_ticket = entry is not None and bool(entry.ticket)

        # Struktur bleibt stabil, nicht anwendbare Eintraege werden ausgegraut -
        # so sitzen die Punkte immer an derselben Stelle.
        items = [
            ContextMenuItem("details", t("menu.details"), enabled=entry is not None),
            ContextMenuItem(
                "open_ticket",
                t("menu.open_ticket"),
                enabled=has_ticket and bool(self._settings.jira_host) and not self._anonymized,
            ),
            ContextMenuItem(
                "ticket_report",
                t("menu.ticket_report"),
                # Anonymisierte Keys sind erfunden - ein Abruf ginge ins Leere.
                enabled=(
                    has_ticket and bool(self._settings.jira_host and self._settings.jira_token) and not self._anonymized
                ),
            ),
            ContextMenuItem.separator(),
            ContextMenuItem("manual_new", t("menu.manual_new"), enabled=event.entry_date is not None),
            ContextMenuItem("manual_edit", t("menu.manual_edit"), enabled=is_manual),
            ContextMenuItem("manual_duplicate", t("menu.manual_duplicate"), enabled=is_manual),
            ContextMenuItem("manual_delete", t("menu.manual_delete"), enabled=is_manual),
        ]

        self._menu_entry = entry
        self._menu_date = event.entry_date
        self.push_screen(
            ContextMenuScreen(items, at=(event.screen_x, event.screen_y)),
            callback=self._on_context_menu,
        )

    def _on_context_menu(self, action: str | None) -> None:
        """Fuehrt die im Kontextmenue gewaehlte Aktion aus."""
        entry = self._menu_entry
        entry_date = self._menu_date
        self._menu_entry = None
        self._menu_date = None

        if action == "details":
            self._show_entry_details(entry)
        elif action == "open_ticket" and entry is not None and entry.ticket:
            host = self._settings.jira_host.rstrip("/")
            with contextlib.suppress(Exception):
                webbrowser.open(f"{host}/browse/{entry.ticket}")
        elif action == "ticket_report" and entry is not None and entry.ticket:
            self._fetch_ticket_report(entry.ticket)
        elif action == "manual_new":
            self._open_manual_dialog(existing=None, default_date=entry_date)
        elif action == "manual_edit" and entry is not None:
            self._open_manual_dialog(existing=self._manual_entries.get(entry.manual_id), default_date=entry.date)
        elif action == "manual_duplicate" and entry is not None:
            self._duplicate_manual(entry)
        elif action == "manual_delete" and entry is not None:
            self._confirm_delete_manual(entry.manual_id, entry)

    def _cursor_entry(self) -> WorklogEntry | None:
        """Eintrag unter dem Tabellen-Cursor, None wenn es keinen gibt."""
        try:
            return self.query_one("#timesheet-table", TimesheetTable).current_entry()
        except Exception:
            return None

    # --- Planungsmodus ---------------------------------------------

    def action_forecast(self) -> None:
        """Schaltet die Planung um: ohne Planung öffnet sich der Dialog, mit Planung wird sie entfernt.

        Die letzten Eingaben bleiben als Vorbelegung erhalten, ändern geht also
        mit zweimal derselben Taste.
        """
        from ticketprofiler_tui.screens.forecast_screen import ForecastScreen

        if self._forecast_plan is not None:
            self._forecast_last = self._forecast_plan
            self._forecast_plan = None
            self._apply_forecast()
            self._write_log(t("log.forecast_cleared"))
            self.notify(t("log.forecast_cleared"))
            return

        last = self._forecast_last
        config = self.query_one("#config-panel", ConfigPanel)
        start = max(date.today(), config.date_from)
        if last is not None:
            end = max(start, last.end)
            per_day, last_day = last.hours_per_day, last.last_day_hours
        else:
            end = max(start, config.date_to)
            per_day, last_day = self._settings.hours_per_day, None
        self.push_screen(
            ForecastScreen(
                start=start,
                end=end,
                hours_per_day=per_day,
                last_day_hours=last_day,
                categories=self._settings.booking_categories,
                booking=last.booking if last is not None else None,
                availability_per_day=self._settings.hours_per_day,
            ),
            callback=self._on_forecast_chosen,
        )

    def _on_forecast_chosen(self, plan: ForecastPlan | None) -> None:
        """Übernimmt die Planung aus dem Dialog und zeigt sie im Kalender."""
        if plan is None:
            return
        self._forecast_plan = plan
        forecast = self._apply_forecast()
        if not forecast and not self._booking_forecast():
            self._forecast_plan = None
            self._apply_forecast()
            self.notify(t("notify.forecast_empty"), severity="warning")
            return
        self._write_log(
            t(
                "log.forecast_set",
                date_from=f"{plan.start:%d.%m.%Y}",
                date_to=f"{plan.end:%d.%m.%Y}",
                planned=format_number(total_rest(forecast, self._booked_by_day())),
            )
        )
        booking_line = self._booking_forecast_summary()
        if booking_line:
            self._write_log(booking_line)
        summary = self._forecast_month_summary(forecast)
        if summary:
            self._write_log(summary)
            self.notify(summary)

    def _planned_category(self) -> BookingCategory | None:
        """Buchungsart der Zusatzplanung, None ohne Zusatzplanung."""
        plan = self._forecast_plan
        if plan is None or plan.booking is None:
            return None
        return next((c for c in self._settings.booking_categories if c.key == plan.booking.category), None)

    def _booking_forecast(self) -> dict[date, float]:
        """Geplante tatsaechliche Zeit der Zusatzplanung je Tag."""
        plan = self._forecast_plan
        if plan is None or plan.booking is None or self._planned_category() is None:
            return {}
        return build_booking_forecast(plan.booking, date.today())

    def _booking_booked_by_day(self) -> dict[date, float]:
        """Schon gebuchte tatsaechliche Zeit der geplanten Buchungsart je Tag."""
        category = self._planned_category()
        if category is None or self._timesheet is None:
            return {}
        booked: dict[date, float] = {}
        for day in self._timesheet.days:
            hours = sum(e.hours for e in day.entries if e.category == category.key)
            if hours > 0:
                booked[day.date] = category.actual_hours(hours)
        return booked

    def _booking_rest_amount(self, year: int, month: int | None = None) -> float:
        """Betrag der noch offenen Zusatzplanung im Monat bzw. im ganzen Jahr."""
        category = self._planned_category()
        if category is None:
            return 0.0
        forecast = self._booking_forecast()
        booked = self._booking_booked_by_day()
        months = [month] if month is not None else list(range(1, 13))
        rest = sum(rest_in_month(forecast, booked, year, m) for m in months)
        return round(category.amount_for_actual(rest, self._settings.hourly_rate), 2)

    def _booking_forecast_summary(self) -> str:
        """Logzeile zur Zusatzplanung, leer ohne Zusatzplanung."""
        category = self._planned_category()
        forecast = self._booking_forecast()
        if category is None or not forecast:
            return ""
        rest = total_rest(forecast, self._booking_booked_by_day())
        return t(
            "log.forecast_booking",
            label=category.label,
            days=len(forecast),
            hours=format_number(rest),
            billable=format_number(rest * category.factor),
        )

    def _booked_by_day(self) -> dict[date, float]:
        """Gebuchte Stunden je Tag aus dem geladenen Monat."""
        if self._timesheet is None:
            return {}
        # Nur normale Arbeit - die Arbeitsplanung fuellt nicht mit Rufbereitschaft auf.
        return {day.date: day.work_hours for day in self._timesheet.days}

    def _apply_forecast(self) -> dict[date, float]:
        """Gibt den Tagesplan an Kalender, Statusleiste und Footer weiter."""
        forecast: dict[date, float] = {}
        if self._forecast_plan is not None:
            forecast = build_forecast(
                self._forecast_plan,
                HolidayService(self._settings.federal_state).is_workday,
                date.today(),
            )
        category = self._planned_category()
        booking_plan = {d: (category, hours) for d, hours in self._booking_forecast().items()} if category else {}
        with contextlib.suppress(Exception):
            cal = self.query_one("#calendar-view", CalendarView)
            cal.set_booking_forecast(booking_plan)
            cal.set_forecast(forecast)
        rest: float | None = None
        booking_amount = 0.0
        if self._forecast_plan is not None and self._timesheet is not None:
            month = self._timesheet.date_from
            rest = rest_in_month(forecast, self._booked_by_day(), month.year, month.month)
            booking_amount = self._booking_rest_amount(month.year, month.month)
        with contextlib.suppress(Exception):
            self.query_one("#summary-panel", SummaryPanel).set_forecast(rest, booking_amount)
        with contextlib.suppress(Exception):
            self.query_one("#timesheet-table", TimesheetTable).set_forecast(forecast)
        self._apply_forecast_to_year(forecast)
        self._update_forecast_label()
        return forecast

    def _apply_forecast_to_year(self, forecast: dict[date, float]) -> None:
        """Offener Rest je Monat für das angezeigte Jahr, samt Statusleiste."""
        with contextlib.suppress(Exception):
            panel = self._year_panel()
            booked = self._booked_by_day()
            plan = {
                month: rest
                for month in range(1, 13)
                if (rest := rest_in_month(forecast, booked, panel.year, month)) > 0
            }
            panel.set_plan(plan)
            if self._active_tab() == "tab-year":
                self._show_year_summary()

    def _update_forecast_label(self) -> None:
        """Footer-Beschriftung des Umschalters: "Forecast" oder "Forecast aus"."""
        key = "binding.forecast_off" if self._forecast_plan is not None else "binding.forecast"
        label = t(key)
        for bound_key, bindings_list in self._bindings.key_to_bindings.items():
            for i, binding in enumerate(bindings_list):
                if binding.action == "forecast":
                    self._bindings.key_to_bindings[bound_key][i] = dataclasses.replace(binding, description=label)
        with contextlib.suppress(Exception):
            self.refresh_bindings()

    def _forecast_month_summary(self, forecast: dict[date, float]) -> str:
        """Gebucht plus offener Rest für den geladenen Monat, als Logzeile."""
        if self._timesheet is None:
            return ""
        month_start = self._timesheet.date_from
        booked = round(sum(day.total_hours for day in self._timesheet.days), 2)
        planned = rest_in_month(forecast, self._booked_by_day(), month_start.year, month_start.month)
        return t(
            "log.forecast_month",
            month=f"{t(f'month.{month_start.month}')} {month_start.year}",
            booked=format_number(booked),
            planned=format_number(planned),
            total=format_number(booked + planned),
        )

    def _config_panel_date_from(self) -> date:
        """Startdatum des eingestellten Zeitraums, als Vorbelegung im Dialog."""
        with contextlib.suppress(Exception):
            return self.query_one("#config-panel", ConfigPanel).date_from
        return date.today()

    def _reload_after_manual_change(self) -> None:
        """Baut den Stundenzettel nach einer Aenderung neu auf (aus dem Cache)."""
        # Die Jahressumme enthaelt die manuellen Zeiten mit - eine neue oder
        # geloeschte Buchung macht sie falsch, auch wenn der Reiter zu ist.
        self._invalidate_year()
        if self._active_tab() == "tab-year":
            self._ensure_year()
        if self._timesheet is None:
            return
        # force_refresh=False: die Jira-Daten liegen noch vor (self._fetched),
        # nur der Merge mit den manuellen Zeiten muss neu laufen.
        self._generate(force_refresh=False, background=self._active_tab() not in _TIMESHEET_TABS)

    def _show_entry_details(self, entry: WorklogEntry | None) -> None:
        """Zeigt Details eines Worklog-Eintrags als Modal."""
        if entry is None:
            return

        from ticketprofiler_tui.screens.detail_screen import DetailScreen

        # Im Anonymisierungs-Modus den Host im Ticket-Link faken, sonst leakt
        # die echte Server-Adresse in der angezeigten URL.
        host = FAKE_HOST if self._anonymized else self._settings.jira_host
        self.push_screen(DetailScreen(entry, jira_host=host))

    # --- Jahresansicht ------------------------------------------------

    def _year_panel(self) -> YearPanel:
        """Liefert den Reiter "Jahresansicht"."""
        return self.query_one("#year-panel", YearPanel)

    def _target_year(self) -> int:
        """Das Jahr, das die Ansicht zeigen soll."""
        return self._settings.year if self._settings.year > 0 else date.today().year

    def _ensure_year(self) -> None:
        """Startet den Jahres-Abruf, wenn dieses Jahr noch nicht geladen ist."""
        if self._target_year() in (self._year_loaded_for, self._year_loading_for):
            return
        if not self._settings_complete():
            self._year_panel().show_message(t("board.needs_settings"))
            return
        self._load_year()

    def _invalidate_year(self) -> None:
        """Verwirft den geladenen Jahrgang - der naechste Blick laedt neu."""
        self._year_loaded_for = None
        self._year_loading_for = None
        self._year_version += 1

    def _show_year_summary(self) -> None:
        """Traegt die Jahreszahlen in die Kennzahlen-Leiste unter dem Reiter.

        Ohne das stuenden dort die Zahlen des laufenden MONATS unter einem
        Jahresraster - dieselbe Beschriftung, andere Bedeutung.
        """
        panel = self._year_panel()
        summary = self.query_one("#summary-panel", SummaryPanel)
        if self._year_loaded_for is None:
            summary.show_items([])
            return

        items = [StatusItem(str(panel.year), f"{format_number(panel.total_hours)}h")]
        # Mit Planung wird die Leiste zu lang - die Arbeitstage stehen ohnehin in der Jahressumme.
        if self._forecast_plan is None:
            items.append(StatusItem(t("summary.workdays"), str(panel.total_days)))
        if panel.total_manual > 0:
            items.append(
                StatusItem(
                    t("summary.manual"),
                    f"{format_number(panel.total_manual)}h",
                    value_style=(
                        f"bold #{self._settings.manual_entry_color}" if self._settings.mark_manual_entries else "bold"
                    ),
                )
            )
        if self._settings.max_yearly_hours > 0:
            diff = panel.total_hours - self._settings.max_yearly_hours
            items.append(StatusItem(t("summary.target"), f"{format_number(self._settings.max_yearly_hours)}h"))
            items.append(
                StatusItem(
                    "",
                    f"{'+' if diff >= 0 else ''}{format_number(diff)}h",
                    value_style="bold red" if diff < 0 else "bold green",
                )
            )
        for total in panel.booking_totals:
            value = f"{compact_hours(total.actual)} ({compact_hours(total.billable)})"
            if self._settings.hourly_rate > 0:
                value += f" · {REDACTED_MONEY if self._anonymized else format_eur(total.amount)}"
            items.append(
                StatusItem(
                    total.category.label,
                    value,
                    value_style=f"bold {category_color(panel, total.category)}",
                )
            )
        if self._settings.hourly_rate > 0:
            # Rechnungssumme ueber alle Toepfe.
            netto = panel.total_hours * self._settings.hourly_rate + panel.total_booking_amount
            brutto = netto * (1.0 + self._settings.vat_rate / 100.0)
            items.append(StatusItem(t("summary.net"), REDACTED_MONEY if self._anonymized else format_eur(netto)))
            items.append(StatusItem(t("summary.gross"), REDACTED_MONEY if self._anonymized else format_eur(brutto)))
        if self._forecast_plan is not None:
            items.extend(
                forecast_items(
                    panel.total_hours + panel.total_plan,
                    self._settings.hourly_rate,
                    self._anonymized,
                    compact=True,
                    extra_amount=panel.total_booking_amount + self._booking_rest_amount(panel.year),
                )
            )
        summary.show_items(items)

    @work(exclusive=True, group="year")
    async def _load_year(self, force_refresh: bool = False) -> None:
        """Laedt zwoelf Monate und fuellt den Reiter "Jahresansicht".

        Eigene Worker-Gruppe: der Abruf darf den laufenden Monats-Abruf
        (``_generate``, Standardgruppe) nicht abbrechen - beide koennen
        nebeneinander laufen, wenn beim Start gleich in den Reiter gewechselt
        wird.

        Args:
            force_refresh:
                Umgeht den Monats-Cache und holt jeden Monat frisch (F5).
                Ohne das zeigte die Jahresansicht nach einer Nachbuchung in
                Jira weiter die alten Zahlen aus dem Cache.
        """
        year = self._target_year()
        version = self._year_version
        self._year_loading_for = year
        # Der Reiter kann waehrend des Abrufs verschwinden (Beenden). Ein
        # Fehlschlag beim Zeichnen darf den Abruf nicht mit einer Ausnahme
        # aus dem Worker heraus beenden.
        #
        # EIGENER Schluessel, nicht der des Logs: die log.*-Texte tragen
        # Rich-Markup ("[bold]...[/bold]"), das im Panel woertlich dastuende.
        with contextlib.suppress(Exception):
            self._year_panel().show_message(t("year.loading", year=year))
        self._write_log("")
        self._write_log(t("log.year_loading", year=year))

        holiday_svc = HolidayService(self._settings.federal_state)
        month_data: dict[int, dict[str, Any]] = {}

        try:
            client = JiraClient(
                host=self._settings.jira_host,
                email=self._settings.email,
                token=self._settings.jira_token,
                budget_field=self._settings.budget_field,
                legacy=self._settings.use_legacy_api,
                # Ohne Proxy scheitert hinter einem Corporate-Proxy jeder Monat,
                # der noch nicht im Cache liegt ("All connection attempts failed").
                proxy=self._settings.proxy_url,
                tls=self.tls_settings,
                on_log=self._write_log,
            )

            cached_count = 0
            fetched_count = 0
            resolver = self._booking_resolver()

            for month in range(1, 13):
                first = date(year, month, 1)
                last = date(year, 12, 31) if month == 12 else date(year, month + 1, 1) - timedelta(days=1)

                target_days = holiday_svc.count_workdays(first, last)
                target_h = target_days * self._settings.hours_per_day

                if first > date.today():
                    month_data[month] = {
                        "actual": 0.0,
                        "target": target_h,
                        "working_days": 0,
                        "target_days": target_days,
                    }
                    continue

                # Cache pruefen fuer abgeschlossene Monate
                if not force_refresh and CacheService.has_cache(year, month, self._settings.cache_key):
                    entries = CacheService.load(year, month, self._settings.cache_key)
                    cached_count += 1
                    source = t("source.cache")
                else:
                    self.sub_title = t("subtitle.loading_month", month=t(f"month.{month}"))
                    entries = await client.get_worklogs(
                        date_from=first,
                        date_to=last,
                    )
                    fetched_count += 1
                    source = ""

                    # Abgeschlossene Monate abgleichen und cachen - nie mit dem
                    # Live-Stand ueberschreiben (Archivierung in Jira).
                    entries = await self._reconcile_with_cache(client, entries, first, last)

                # Manuelle Zeiten erst nach dem Cache dazumischen (siehe
                # action_refresh) - sonst fehlen sie in der Jahressumme.
                entries = entries + self._manual_entries.worklogs_between(first, last)

                # Buchungsarten herausrechnen - Soll, Kontingent und Mehrarbeit
                # sehen nur normale Arbeit, die Toepfe stehen getrennt daneben.
                booking = resolver.split_entries(entries, self._settings.hourly_rate)
                actual = booking.work_hours
                manual = sum(e.hours for e in entries if e.manual and not e.category)
                worked_dates = len({e.date for e in entries if not e.category})

                month_data[month] = {
                    "actual": actual,
                    "manual": manual,
                    "target": target_h,
                    "working_days": worked_dates,
                    "target_days": target_days,
                    "booking": booking.totals,
                }

                self._write_log(
                    t(
                        "log.year_month",
                        month=t(f"month.{month}"),
                        hours=format_number(actual, 1),
                        days=worked_dates,
                        source=source,
                    )
                )

            self._restore_subtitle()

            total = sum(d.get("actual", 0.0) for d in month_data.values())
            self._write_log(
                t(
                    "log.year_done",
                    hours=format_number(total, 1),
                    fetched=fetched_count,
                    cached=cached_count,
                )
            )

            panel = self._year_panel()
            panel.set_anonymized(self._anonymized)
            panel.set_year(
                year=year,
                month_data=month_data,
                max_yearly_hours=self._settings.max_yearly_hours,
                hourly_rate=self._settings.hourly_rate,
                vat_rate=self._settings.vat_rate,
                vacation_days=self._settings.vacation_days,
                hours_per_day=self._settings.hours_per_day,
                federal_state=self._settings.federal_state,
                mark_manual=self._settings.mark_manual_entries,
                manual_color=self._settings.manual_entry_color,
            )
            if version == self._year_version:
                self._year_loaded_for = year
                self._year_loading_for = None
            elif self._active_tab() == "tab-year":
                # Waehrend des Ladens verworfen und seither nicht neu angefordert.
                self.call_after_refresh(self._ensure_year)
            if self._active_tab() == "tab-year":
                self._show_year_summary()

        except Exception as exc:
            if version == self._year_version:
                self._year_loading_for = None
            self._restore_subtitle()
            # Der Reiter darf nicht mit "Lade ..." stehenbleiben, wenn der
            # Abruf gescheitert ist - sonst sieht er aus wie ein Haenger.
            with contextlib.suppress(Exception):
                self._year_panel().show_message(t("year.failed", error=exc))
            self._write_log(t("log.error", error=escape(str(exc))))
            self.notify(t("notify.error", error=exc), severity="error")

    def action_toggle_anon(self) -> None:
        """Anonymisiert/de-anonymisiert die Daten fuer Screenshots."""
        # Auch eine geladene Ticket-Ansicht oder die Jahresansicht zaehlt: wer
        # nur sie geoeffnet hat, muss sie fuer einen Screenshot ebenso
        # zensieren koennen.
        if (
            self._timesheet is None
            and not any(self._real_boards.values())
            and self._year_loaded_for is None
            and self._real_new is None
        ):
            self.notify(t("notify.generate_first", shortcut=self._key_hint("refresh")), severity="warning")
            return

        self._anonymized = not self._anonymized
        self._restore_subtitle()
        self._show_profile_name()
        self._refresh_boards_anonymization()
        with contextlib.suppress(Exception):
            self._new_panel().set_display(self._display_new if self._anonymized else None)
        # Die Jahresansicht bleibt beim Umschalten stehen - ihre Geldbetraege
        # muessen trotzdem mitziehen, sonst steht der Umsatz im Screenshot.
        with contextlib.suppress(Exception):
            self._year_panel().set_anonymized(self._anonymized)
            if self._active_tab() == "tab-year":
                self._show_year_summary()

        if self._timesheet is None:
            # Nur Ticket-Ansichten geladen - fuer den Stundenzettel gibt es
            # nichts umzuschalten.
            self._rerender_log()
            self.query_one("#config-panel", ConfigPanel).set_anonymized(self._anonymized)
            self.notify(t("notify.anonymized" if self._anonymized else "notify.deanonymized"))
            return

        table = self.query_one("#timesheet-table", TimesheetTable)
        cal = self.query_one("#calendar-view", CalendarView)
        summary = self.query_one("#summary-panel", SummaryPanel)
        config = self.query_one("#config-panel", ConfigPanel)
        # Geldbetraege (Netto/Brutto) im Summary zensieren bzw. wieder zeigen.
        summary.set_anonymized(self._anonymized)
        # Host + E-Mail im Config-Header zensieren bzw. wieder zeigen.
        config.set_anonymized(self._anonymized)
        # Log neu rendern, damit E-Mail/Host in bereits geschriebenen Zeilen
        # zensiert bzw. wieder gezeigt werden.
        self._rerender_log()

        if self._anonymized:
            from ticketprofiler_tui.services.anonymizer import anonymize_timesheet

            anon_ts = anonymize_timesheet(self._timesheet)
            table.load_timesheet(anon_ts, missing_days=self._missing_days)
            cal.load_timesheet(anon_ts, missing_days=self._missing_days, holidays=self._holidays)
            self.notify(t("notify.anonymized"))
        else:
            table.load_timesheet(self._timesheet, missing_days=self._missing_days)
            cal.load_timesheet(self._timesheet, missing_days=self._missing_days, holidays=self._holidays)
            self.notify(t("notify.deanonymized"))
        # Die Setter der Leiste zeichnen den Stundenzettel - vorne kann eine
        # andere Ansicht stehen.
        self._restore_summary()

    def _restore_subtitle(self) -> None:
        """Untertitel ohne laufenden Abruf: nur der Hinweis auf die Zensur."""
        self.sub_title = t("subtitle.anonymized") if self._anonymized else ""

    def _refresh_boards_anonymization(self) -> None:
        """Zeichnet die geladenen Ticket-Ansichten im aktuellen Modus neu."""
        with contextlib.suppress(Exception):
            self._board_widget(MODE_TEAM).set_person_labels(self._display_person)
        with contextlib.suppress(Exception):
            self._new_panel().set_person_labels(self._display_person)
        for mode, board in self._real_boards.items():
            if board is None:
                continue
            with contextlib.suppress(Exception):
                self._board_widget(mode).set_board(self._display_board(board))
        active = self._board_mode()
        if active is not None:
            self._show_board_summary(active)

    def action_reset_cache(self) -> None:
        """Fragt nach und verschiebt den Worklog-Cache dann in den Papierkorb."""
        from ticketprofiler_tui.services import cache_service

        if not cache_service.CACHE_DIR.is_dir():
            self._write_log(t("log.cache_empty"))
            self.notify(t("notify.cache_empty"))
            return
        count = len(list(cache_service.CACHE_DIR.glob("*.json")))
        # Der Cache haelt Buchungen auf archivierten Tickets, die kein Abruf
        # zurueckholt - deshalb nie ohne Rueckfrage.
        self.push_screen(
            ConfirmScreen(
                t("confirm.reset_cache", count=count, trash=str(cache_service.trash_dir())),
                title=t("confirm.reset_cache_title"),
                ok_label=t("confirm.reset_cache_ok"),
            ),
            callback=self._on_reset_cache_confirmed,
        )

    def _on_reset_cache_confirmed(self, confirmed: bool | None) -> None:
        """Callback der Rueckfrage: verschiebt nur bei ausdruecklicher Zustimmung."""
        from ticketprofiler_tui.services.cache_service import move_cache_to_trash

        if not confirmed:
            return
        # Ohne Cache stimmt auch die Jahresansicht nicht mehr: sie ist genau
        # aus diesen Dateien zusammengesetzt.
        self._invalidate_year()
        result = move_cache_to_trash()
        if result is None:
            self._write_log(t("log.cache_empty"))
            self.notify(t("notify.cache_empty"))
            return
        self._write_log(t("log.cache_cleared", count=result.count, target=str(result.target)))
        self.notify(t("notify.cache_cleared", count=result.count))

    # --- Ticket-Ansichten ---------------------------------------------

    # --- Neue Tickets ---------------------------------------------------

    def _new_panel(self) -> NewTicketsPanel:
        """Das Widget des Reiters "Neue Tickets"."""
        return self.query_one("#new-tickets", NewTicketsPanel)

    @staticmethod
    def _display_new(tickets: list[BoardTicket]) -> list[BoardTicket]:
        """Die Screenshot-Kopie einer Liste - ueber dieselbe Umformung wie die Ticketlisten."""
        from ticketprofiler_tui.services.anonymizer import anonymize_board

        return anonymize_board(Board(groups=[Group(role=Role.UNKNOWN, tickets=tickets)], tickets=tickets)).tickets

    def _ensure_new(self) -> None:
        """Startet den Abruf der neuen Tickets, wenn noch nichts geladen ist.

        Ein Abruf ueber den laengsten Zeitraum und alle Mitglieder. Person und
        Zeitraum filtern danach lokal im Widget.
        """
        if self._new_loaded:
            return
        panel = self._new_panel()
        if not self._settings_complete():
            panel.show_message(t("board.needs_settings"))
            return
        members = [m for m in self._members().members if m.account_ids]
        if not members:
            panel.show_message(t("new.needs_team"))
            return
        self._new_loaded = True
        self._real_new = None
        panel.show_message(t("new.loading"))
        self.run_worker(self._load_new(members, panel.since_longest()), group="new-tickets", exclusive=True)

    async def _load_new(self, members: list[TeamMember], since: date) -> None:
        """Holt die Liste und uebergibt sie an das Widget."""
        panel = self._new_panel()
        try:
            tickets = await load_new_tickets(
                self._settings, config_from(self._settings), members, since, on_log=self._write_log
            )
        except AccountIdError:
            self._new_failed(t("new.bad_account"))
            return
        except JiraClientError as exc:
            self._new_failed(t("new.failed", error=str(exc)))
            return
        except Exception as exc:  # noqa: BLE001 - ein Abruf darf nie unbemerkt sterben
            self._new_failed(t("new.failed", error=f"{type(exc).__name__}: {exc}"))
            return
        self._real_new = tickets
        panel.set_display(self._display_new if self._anonymized else None)
        panel.set_tickets(tickets)
        self._update_new_tab_label()
        self._write_log(t("new.loaded", count=len(tickets), date=f"{since:%d.%m.%Y}"))
        if self._active_tab() == "tab-new":
            self._show_new_summary()

    def _new_failed(self, message: str) -> None:
        """Meldet einen gescheiterten Abruf - der naechste Blick versucht es erneut."""
        self._new_loaded = False
        self._new_panel().show_message(message)
        self._write_log(f"[red]{escape(message)}[/red]")
        self.notify(message, severity="error")

    def _show_new_summary(self) -> None:
        """Traegt die Anzahl der sichtbaren neuen Tickets in die Zusammenfassung ein."""
        summary = self.query_one("#summary-panel", SummaryPanel)
        panel = self._new_panel()
        if panel.tickets is None:
            summary.show_items([])
            return
        summary.show_items(
            [
                StatusItem(t("new.summary.tickets"), str(len(panel.filtered())), value_style="bold"),
                StatusItem(t("new.summary.since"), f"{panel.since():%d.%m.%Y}"),
            ]
        )

    def on_new_tickets_panel_window_changed(self, event: NewTicketsPanel.WindowChanged) -> None:
        """Merkt sich den Zeitraum fuer den naechsten Start."""
        event.stop()
        self._settings.new_tickets_window = event.kind
        self._settings.save()

    def on_new_tickets_panel_count_changed(self, event: NewTicketsPanel.CountChanged) -> None:
        """Filter oder Inhalt haben sich geaendert - Reitertitel und Zusammenfassung nachziehen."""
        event.stop()
        self._update_new_tab_label()
        if self._active_tab() == "tab-new":
            self._show_new_summary()

    def _update_new_tab_label(self) -> None:
        """Traegt die Anzahl in den Reitertitel - dann sieht man sie schon beim Start.

        Aus dem aktuellen Stand des Widgets, nicht aus der Nachricht: der
        Ladehinweis und die fertige Liste melden sich kurz nacheinander, und
        welche Meldung zuletzt ankommt, darf den Titel nicht bestimmen.
        """
        panel = self._new_panel()
        label = t("tab.new_tickets")
        if panel.tickets is not None:
            label = f"{label} ({len(panel.filtered())})"
        with contextlib.suppress(Exception):
            self.query_one("#view-tabs", TabbedContent).get_tab("tab-new").label = label

    def _board_widget(self, mode: str) -> TicketBoardTable:
        """Liefert die Tabelle einer Ansicht."""
        return self.query_one(f"#board-{mode}", TicketBoardTable)

    def _members(self) -> Roster:
        """Die Merkliste "Mein Team" aus den Einstellungen."""
        return from_storage(self._settings.team_members)

    def _member_names(self) -> list[str]:
        """Namen der Merkliste, in der Reihenfolge der Anzeige."""
        return [member.display_name for member in self._members().members]

    def _current_member(self) -> TeamMember | None:
        """Die im Reiter "Mein Team" gewaehlte Person, oder None.

        Ein Gast steht nicht auf der Merkliste - fuer ihn gilt der Eintrag,
        den show_person_tickets angelegt hat.
        """
        with contextlib.suppress(Exception):
            widget = self._board_widget(MODE_TEAM)
            if widget.guest_selected:
                return self._team_guest
            name = widget.member
            if name:
                return self._members().find(name)
        return None

    def on_ticket_board_table_member_changed(self, event: TicketBoardTable.MemberChanged) -> None:
        """Eine andere Person wurde gewaehlt - die Ansicht wird neu geholt.

        Ein Personenwechsel ist kein Filter auf denselben Bestand, sondern
        ein anderer Bestand. Die alte Liste stehen zu lassen, waehrend oben
        schon der neue Name steht, waere die gefaehrlichste Variante.
        """
        event.stop()
        self._board_loaded[MODE_TEAM] = False
        self._real_boards[MODE_TEAM] = None
        self._ensure_board(MODE_TEAM)

    def show_person_tickets(self, account_id: str, name: str) -> None:
        """Oeffnet "Mein Team" mit den Tickets einer Person.

        Erkannt wird sie an der accountId, nicht am Namen - die Merkliste
        fuehrt Personen bewusst unter eigenem Namen. Wer dort nicht steht,
        erscheint voruebergehend als Gast.

        Args:
            account_id:
                accountId der Person. Eine ungueltige Kennung aendert nichts.
            name:
                Anzeigename aus Jira, fuer den Gast-Eintrag.
        """
        try:
            checked = check_account_id(account_id)
        except AccountIdError:
            return
        widget = self._board_widget(MODE_TEAM)
        member = next((m for m in self._members().members if checked in m.account_ids), None)
        if member is not None:
            self._team_guest = None
            widget.clear_guest()
            widget.select_member(member.display_name)
        else:
            self._team_guest = TeamMember(display_name=name, account_ids=(checked,))
            widget.show_guest(name)
        self._board_loaded[MODE_TEAM] = False
        self._real_boards[MODE_TEAM] = None
        tabs = self.query_one("#view-tabs", TabbedContent)
        if tabs.active == "tab-team":
            self._ensure_board(MODE_TEAM)
        else:
            # Der Reiterwechsel laedt die Ansicht, siehe on_tabbed_content_tab_activated.
            tabs.active = "tab-team"

    def on_ticket_board_table_guest_add_requested(self, event: TicketBoardTable.GuestAddRequested) -> None:
        """Nimmt den Gast dauerhaft in die Merkliste auf.

        Gibt es den Namen dort schon, bekommt der neue Eintrag eine Nummer -
        zwei Menschen koennen gleich heissen, und die Auswahl geht ueber den
        Namen.
        """
        event.stop()
        guest = self._team_guest
        if guest is None:
            return
        roster = self._members()
        taken = {m.display_name.casefold() for m in roster.members}
        name = guest.display_name
        number = 2
        while name.casefold() in taken:
            name = f"{guest.display_name} ({number})"
            number += 1
        roster.members.append(guest.with_name(name))
        self._settings.team_members = to_storage(roster)
        self._settings.save()
        self._team_guest = None
        widget = self._board_widget(MODE_TEAM)
        widget.clear_guest()
        widget.set_members(self._member_names())
        # Dieselbe Person, die geladenen Tickets bleiben also richtig.
        widget.select_member(name)
        self.notify(t("notify.guest_added", name=name))

    def _adopt_guest_from_roster(self) -> None:
        """Loest den Gast auf, sobald seine Kennung auf der Merkliste steht.

        War er gewaehlt, rueckt die Auswahl auf den Eintrag der Merkliste -
        dieselbe Person, die geladenen Tickets bleiben also richtig.
        """
        guest = self._team_guest
        if guest is None:
            return
        member = next(
            (m for m in self._members().members if set(guest.account_ids) & set(m.account_ids)),
            None,
        )
        if member is None:
            return
        self._team_guest = None
        widget = self._board_widget(MODE_TEAM)
        was_selected = widget.guest_selected
        widget.clear_guest()
        if was_selected:
            widget.select_member(member.display_name)

    def _board_mode(self) -> str | None:
        """Ansicht des aktiven Reiters, None ausserhalb der Ticket-Reiter."""
        return _BOARD_TABS.get(self._active_tab())

    def _reload_board(self, mode: str) -> None:
        """Laedt die Ticket-Ansicht eines Reiters neu."""
        self._board_loaded[mode] = False
        if mode == MODE_ASSIGNED:
            self._reset_stats()
        self._ensure_board(mode)

    def _reset_stats(self) -> None:
        """Verwirft die Auswertung. Ein offener Bereich fordert sie gleich neu an."""
        self._stats_loaded = False
        with contextlib.suppress(Exception):
            self.query_one("#board-stats", TicketStatsPanel).reset()

    def _ensure_board(self, mode: str) -> None:
        """Startet den Abruf, wenn diese Ansicht noch nichts geladen hat."""
        if self._board_loaded.get(mode):
            return
        if not self._settings_complete():
            self._board_widget(mode).show_message(t("board.needs_settings"))
            return
        if mode == MODE_TEAM and self._current_member() is None:
            self._board_widget(mode).show_message(t("board.needs_team"))
            return
        self._board_loaded[mode] = True
        self._board_widget(mode).show_message(t("board.loading"))
        # Eigene Gruppe je Ansicht: ein Wechsel des Reiters darf den Abruf
        # der anderen Ansicht nicht abwuergen.
        self.run_worker(
            self._load_board_view(mode),
            group=f"board-{mode}",
            exclusive=True,
        )

    def on_ticket_stats_panel_requested(self, event: TicketStatsPanel.Requested) -> None:
        """Der Auswertungs-Bereich wurde aufgeklappt und will Zahlen sehen."""
        event.stop()
        if self._stats_loaded or not self._settings_complete():
            return
        self._stats_loaded = True
        self.query_one("#board-stats", TicketStatsPanel).show_message(t("board.stats.loading"))
        self.run_worker(self._load_board_stats(), group="board-stats", exclusive=True)

    async def _load_board_view(self, mode: str) -> None:
        """Holt eine Ticket-Ansicht und uebergibt sie an die Tabelle."""
        widget = self._board_widget(mode)
        try:
            board = await load_board(
                self._settings,
                config_from(self._settings),
                mode,
                on_worklog_check=lambda count: self._write_log(t("board.worklog_check", count=count)),
                on_log=self._write_log,
                member=self._current_member() if mode == MODE_TEAM else None,
            )
        except AccountIdError:
            # Ohne eigene Kennung sind die Quellen "bearbeitet" und
            # "erwaehnt" nicht abfragbar. Das betrifft nur den Legacy-Modus.
            self._board_failed(widget, t("board.needs_account"))
            return
        except JiraClientError as exc:
            self._board_failed(widget, t("board.failed", error=str(exc)))
            return
        except Exception as exc:  # noqa: BLE001 - ein Abruf darf nie unbemerkt sterben
            self._board_failed(widget, t("board.failed", error=f"{type(exc).__name__}: {exc}"))
            return

        self._real_boards[mode] = board
        widget.set_board(self._display_board(board))
        self._write_log(t("board.loaded", count=board.count))
        if board.unknown_status:
            # Nicht verschweigen: was hier auftaucht, gehoert in die
            # Einstellungen - sonst ordnet Jira den Status grob selbst zu.
            self._write_log(
                t(
                    "board.unknown_status",
                    count=len(board.unknown_status),
                    names=", ".join(board.unknown_status),
                )
            )
        if self._board_mode() == mode:
            self._show_board_summary(mode)

    def _display_board(self, board: Board) -> Board:
        """Liefert die anzuzeigende Fassung einer Ansicht.

        Im Screenshot-Modus eine anonymisierte Kopie: Ticketnummern, Titel
        und Statusnamen sind Betriebsinterna und haben in einem Bild nichts
        verloren. Liegezeiten, Merkmale und die Gruppierung bleiben - sie
        verraten nichts und tragen die Aussage.
        """
        if not self._anonymized:
            return board
        from ticketprofiler_tui.services.anonymizer import anonymize_board

        return anonymize_board(board)

    def _board_failed(self, widget: TicketBoardTable, message: str) -> None:
        """Meldet einen gescheiterten Abruf und gibt die Ansicht wieder frei."""
        widget.show_message(message)
        self._write_log(f"[red]{escape(message)}[/red]")
        self.notify(message, severity="error")
        # Ein gescheiterter Abruf darf nicht als geladen gelten, sonst laesst
        # sich die Ansicht nur noch ueber die Taste wiederholen.
        self._board_loaded[self._mode_of(widget)] = False

    @staticmethod
    def _mode_of(widget: TicketBoardTable) -> str:
        """Ansicht eines Tabellen-Widgets, abgeleitet aus seiner Kennung."""
        for mode in _BOARD_TABS.values():
            if widget.id == f"board-{mode}":
                return mode
        return MODE_ASSIGNED

    async def _load_board_stats(self) -> None:
        """Holt die Ticket-Historie fuer die Auswertung."""
        panel = self.query_one("#board-stats", TicketStatsPanel)
        try:
            stats = await load_statistics(self._settings, on_log=self._write_log)
        except Exception as exc:  # noqa: BLE001 - die Auswertung ist Beiwerk
            panel.show_message(t("board.stats.failed", error=f"{type(exc).__name__}: {exc}"))
            self._stats_loaded = False
            return
        panel.set_statistics(stats)

    def _restore_summary(self) -> None:
        """Stellt die Kennzahlen-Leiste der gerade sichtbaren Ansicht wieder her.

        Gebraucht, wenn ein Abruf im Hintergrund gelaufen ist und dabei die
        Zahlen seiner eigenen Ansicht hinterlegt hat - angezeigt gehoert
        weiterhin, was vorne steht.
        """
        with contextlib.suppress(Exception):
            if self._active_tab() == "tab-year":
                self._show_year_summary()
                return
            if self._active_tab() == "tab-new":
                self._show_new_summary()
                return
            mode = self._board_mode()
            if mode is not None:
                self._show_board_summary(mode)
                return
            self.query_one("#summary-panel", SummaryPanel).refresh_timesheet()

    def _show_board_summary(self, mode: str) -> None:
        """Traegt die Kennzahlen einer Ansicht in die Zusammenfassung ein."""
        board = self._board_widget(mode).board
        summary = self.query_one("#summary-panel", SummaryPanel)
        if board is None:
            summary.show_items([])
            return
        summary.show_items(self._board_items(board, mode))

    def _display_person(self, name: str) -> str:
        """Name fuer die Anzeige, im Screenshot-Modus durchnummeriert statt echt."""
        if not self._anonymized:
            return name
        names = self._member_names()
        number = names.index(name) + 1 if name in names else len(names) + 1
        return t("anonymous.person", number=number)

    def _board_items(self, board: Board, mode: str) -> list[StatusItem]:
        """Baut die Kennzahlen einer Ticket-Ansicht.

        Gezeigt wird nur, was auch vorkommt: eine Leiste voller Nullen sagt
        nichts und verdeckt die Zahl, auf die es ankommt.
        """
        items: list[StatusItem] = []
        if mode == MODE_TEAM:
            # Wessen Bestand hier steht, gehoert neben die Zahl. Eine nackte
            # Anzahl liest sich in einer Fremdsicht wie die eigene.
            member = self._current_member()
            if member is not None:
                items.append(
                    StatusItem(
                        t("board.summary.member"),
                        self._display_person(member.display_name),
                        value_style="bold",
                    )
                )
        items.append(StatusItem(t("board.summary.tickets"), str(board.count)))

        for marker, label, style in (
            (Marker.PILE_OF_SHAME, "board.summary.pile_of_shame", "bold red"),
            (Marker.HANDBACK, "board.summary.handback", "bold"),
            (Marker.ACCEPTANCE, "board.summary.acceptance", "bold"),
        ):
            count = len(board.with_marker(marker))
            if count:
                items.append(StatusItem(t(label), str(count), value_style=style))

        backlog = sum(group.count for group in board.groups if group.role is Role.BACKLOG)
        if backlog:
            items.append(StatusItem(t("board.summary.backlog"), str(backlog)))

        oldest = max((ticket.idle_workdays for ticket in board.tickets), default=0.0)
        if oldest > 0:
            items.append(
                StatusItem(
                    t("board.summary.oldest"),
                    t("board.stats.workdays", value=format_number(oldest, decimals=0)),
                )
            )

        if mode == MODE_RELEVANT and self._settings.board_window_days > 0:
            items.append(
                StatusItem(
                    t("board.summary.window"),
                    t("board.summary.window_value", days=self._settings.board_window_days),
                )
            )

        if board.unknown_status:
            items.append(
                StatusItem(
                    t("board.summary.unassigned"),
                    str(len(board.unknown_status)),
                    value_style="bold yellow",
                )
            )
        return items

    def _invalidate_boards(self) -> None:
        """Verwirft die geladenen Ansichten nach einer Aenderung der Zuordnung.

        Die Statuszuordnung veraendert jede Gruppe und jedes Merkmal - ein
        weiterhin angezeigtes altes Board waere schlicht falsch.
        """
        self._board_loaded = dict.fromkeys(_BOARD_TABS.values(), False)
        self._real_boards = dict.fromkeys(_BOARD_TABS.values())
        self._reset_stats()
        for mode in _BOARD_TABS.values():
            with contextlib.suppress(Exception):
                widget = self._board_widget(mode)
                widget.set_jira_host(self._settings.jira_host)
                widget.show_message(t("board.loading"))
        active = self._board_mode()
        if active is not None:
            self._ensure_board(active)

    def on_ticket_board_table_ticket_selected(self, event: TicketBoardTable.TicketSelected) -> None:
        """Enter auf einem Ticket oeffnet es im Browser."""
        event.stop()
        if event.ticket is not None and event.ticket.url:
            webbrowser.open(event.ticket.url)

    def on_ticket_board_table_ticket_right_clicked(self, event: TicketBoardTable.TicketRightClicked) -> None:
        """Oeffnet das Kontextmenue einer Ticketzeile."""
        event.stop()
        if event.ticket is None:
            return
        self._menu_ticket = event.ticket
        # Reihenfolge: erst der Schluessel, dann die Beschriftung - und die
        # Position kommt als Schluesselwort. Beides andersherum kostet die
        # ganze Anwendung, siehe den Test zu diesem Pfad.
        has_access = bool(self._settings.jira_host and self._settings.jira_token)
        items = [
            ContextMenuItem(
                "open_ticket",
                t("menu.open_ticket"),
                enabled=bool(event.ticket.url) and not self._anonymized,
            ),
            ContextMenuItem(
                "ticket_report",
                t("menu.ticket_report"),
                # Anonymisierte Schluessel sind erfunden - ein Abruf ginge
                # ins Leere.
                enabled=has_access and not self._anonymized,
            ),
            ContextMenuItem.separator(),
            *self._person_menu_items(event.ticket),
        ]
        self.push_screen(
            ContextMenuScreen(items, at=(event.screen_x, event.screen_y)),
            callback=self._on_board_menu,
        )

    def _on_board_menu(self, action: str | None) -> None:
        """Fuehrt die im Kontextmenue der Ansicht gewaehlte Aktion aus."""
        ticket = self._menu_ticket
        self._menu_ticket = None
        if ticket is None or action is None:
            return
        if action == "open_ticket" and ticket.url:
            webbrowser.open(ticket.url)
        elif action == "ticket_report":
            self._fetch_ticket_report(ticket.key)
        elif action.startswith(_PERSON_ACTION):
            number = action.removeprefix(_PERSON_ACTION)
            if number.isdigit() and int(number) < len(self._menu_people):
                name, account_id = self._menu_people[int(number)]
                self.show_person_tickets(account_id, name)
        elif action.startswith(_TEAM_ADD_ACTION):
            number = action.removeprefix(_TEAM_ADD_ACTION)
            if number.isdigit() and int(number) < len(self._menu_people):
                name, account_id = self._menu_people[int(number)]
                self.add_person_to_team(account_id, name)

    def _person_menu_items(self, ticket: BoardTicket) -> list[ContextMenuItem]:
        """Eintraege "Tickets von ... anzeigen" fuer Bearbeiter und Autor.

        Je Person ein Eintrag, dieselbe Person nur einmal. Ohne Person mit
        brauchbarer Kennung bleibt ein ausgegrauter Eintrag stehen - so ist
        das Menue an jeder Zeile gleich aufgebaut. Im Screenshot-Modus
        gesperrt: die Namen sind dort erfunden.

        Args:
            ticket:
                Das Ticket der angeklickten Zeile.

        Returns:
            Die Eintraege in der Reihenfolge Bearbeiter, Autor.
        """
        people: list[tuple[str, str]] = []
        if not self._anonymized:
            for name, account_id in (
                (ticket.assignee, ticket.assignee_id),
                (ticket.reporter, ticket.reporter_id),
            ):
                try:
                    checked = check_account_id(account_id)
                except AccountIdError:
                    continue
                if name and all(checked != known for _, known in people):
                    people.append((name, checked))
        self._menu_people = people
        if not people:
            return [ContextMenuItem(f"{_PERSON_ACTION}none", t("menu.person_tickets_none"), enabled=False)]
        # Wer schon auf der Merkliste steht, bekommt kein "hinzufuegen".
        team_ids = {a for member in self._members().members for a in member.account_ids}
        items: list[ContextMenuItem] = []
        for number, (name, account_id) in enumerate(people):
            items.append(ContextMenuItem(f"{_PERSON_ACTION}{number}", t("menu.person_tickets", name=name)))
            if account_id not in team_ids:
                items.append(ContextMenuItem(f"{_TEAM_ADD_ACTION}{number}", t("menu.add_to_team", name=name)))
        return items

    def add_person_to_team(self, account_id: str, name: str) -> None:
        """Nimmt eine Person aus einem Kontextmenue in die Merkliste auf.

        Args:
            account_id:
                accountId der Person. Eine unbrauchbare Kennung aendert nichts.
            name:
                Anzeigename aus Jira.
        """
        try:
            roster, entry, added = add_person(self._members(), account_id, name)
        except AccountIdError:
            return
        if not added:
            self.notify(t("notify.already_in_team", name=entry))
            return
        self._settings.team_members = to_storage(roster)
        self._settings.save()
        with contextlib.suppress(Exception):
            self._board_widget(MODE_TEAM).set_members(self._member_names())
        with contextlib.suppress(Exception):
            self._new_panel().set_members(self._member_names())
        self._adopt_guest_from_roster()
        # Die neuen Tickets fragen die Merkliste ab - beim naechsten Blick neu holen.
        self._new_loaded = False
        if self._active_tab() == "tab-new":
            self._ensure_new()
        self.notify(t("notify.guest_added", name=entry))

    def action_next_tab(self) -> None:
        """Wechselt zum naechsten Reiter (im Kreis).

        Die Reihenfolge kommt aus dem TabbedContent SELBST. Vorher stand sie
        hier als Liste im Code und lief zweimal aus dem Tritt: erst blieb
        "Mein Team" liegen, dann die Jahresansicht - beide waren angelegt,
        aber TAB sprang an ihnen vorbei, weil sie niemand nachgetragen hatte.
        """
        tabs = self.query_one("#view-tabs", TabbedContent)
        order = [pane.id for pane in tabs.query(TabPane) if pane.id]
        if not order:
            return
        try:
            index = order.index(tabs.active)
        except ValueError:
            index = 0
        tabs.active = order[(index + 1) % len(order)]

    def action_focus_filter(self) -> None:
        """Fokussiert das Suchfeld des aktiven Reiters.

        In den Ticket-Ansichten ist das ihr eigenes Feld - ausserhalb wird in
        die Liste gewechselt, weil / dort seit jeher den Filter oeffnet.
        """
        mode = self._board_mode()
        if mode is not None:
            self._board_widget(mode).focus_search()
            return
        tabs = self.query_one("#view-tabs", TabbedContent)
        if tabs.active != "tab-list":
            tabs.active = "tab-list"
        self.query_one("#timesheet-table", TimesheetTable).focus_search()

    def on_timesheet_table_filter_history_changed(
        self,
        event: TimesheetTable.FilterHistoryChanged,
    ) -> None:
        """Persistiert den Such-Verlauf der Liste in den Settings."""
        self._settings.search_history = event.history
        self._settings.save()

    def on_timesheet_table_column_widths_changed(
        self,
        event: TimesheetTable.ColumnWidthsChanged,
    ) -> None:
        """Persistiert die gezogenen Spaltenbreiten der Liste."""
        self._settings.column_widths = event.widths
        self._settings.save()

    def action_toggle_log(self) -> None:
        """Blendet den Log-Bereich ein/aus."""
        panel = self.query_one("#log-panel", LogPanel)
        panel.toggle()
        self._apply_log_visibility(not panel.has_class("-log-hidden"))

    def on_log_panel_hidden(self, message: LogPanel.Hidden) -> None:
        """Persistiert das Ausblenden des Logs ueber das Kontextmenue."""
        self._apply_log_visibility(False)

    def _apply_log_visibility(self, visible: bool) -> None:
        """Synchronisiert Splitter und Settings mit der Log-Sichtbarkeit."""
        splitter = self.query_one("#log-splitter", HorizontalSplitter)
        splitter.set_class(not visible, "-log-hidden")
        if not visible:
            # Eine zuvor gezogene Drag-Hoehe zuruecksetzen, sonst bleibt unter
            # den Tabs eine Luecke wo das Log-Panel war.
            self.query_one("#view-tabs").styles.height = "4fr"
        self._settings.log_visible = visible
        self._settings.save()

    def action_prev_month(self) -> None:
        """Wechselt zum vorherigen Monat (Generate folgt via MonthChanged)."""
        self.query_one("#config-panel", ConfigPanel).prev_month()

    def action_next_month(self) -> None:
        """Wechselt zum naechsten Monat (Generate folgt via MonthChanged)."""
        self.query_one("#config-panel", ConfigPanel).next_month()

    def action_current_month(self) -> None:
        """Springt auf den laufenden Monat (Generate folgt via MonthChanged)."""
        self.query_one("#config-panel", ConfigPanel).current_month()

    def on_config_panel_month_changed(self, event: ConfigPanel.MonthChanged) -> None:
        """Reagiert auf die Zeitraum-Pfeile im ConfigPanel (Tastatur + Maus)."""
        # Entprellen: Wer mehrere Monate am Stueck blaettert, soll nicht pro
        # Tastendruck einen Abruf starten, der sofort wieder abgebrochen wird.
        # Geladen wird erst, wenn die Navigation kurz zur Ruhe kommt.
        if self._month_timer is not None:
            self._month_timer.stop()
        # Navigation darf den Cache nutzen (schnelles Blaettern) - nur die
        # F5 (action_refresh) erzwingt einen frischen Abruf.
        self._month_timer = self.set_timer(
            _MONTH_DEBOUNCE_SECONDS,
            self._load_navigated_month,
        )

    def _load_navigated_month(self) -> None:
        """Laedt den Monat, bei dem die Navigation zur Ruhe gekommen ist."""
        self._month_timer = None
        self._generate(force_refresh=False, background=self._active_tab() not in _TIMESHEET_TABS)

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        """Steuert die Sichtbarkeit kontextabhaengiger Bindings."""
        # ModalScreen-Isolation: bei offenem Dialog alle App-Bindings sperren.
        if len(self.screen_stack) > 1:
            return None
        if action == "export" and self._timesheet is None:
            return None
        if action == "refresh":
            # Ohne Zugangsdaten gibt es nichts zu holen - dann fuehrt die
            # Taste in eine Fehlermeldung statt zu einem Ergebnis.
            return True if self._settings_complete() else None
        # Loeschen nur anbieten, wenn der Cursor wirklich auf einem manuellen
        # Eintrag steht - sonst laeuft die Taste ins Leere.
        #
        # Markierbare Stundenzettel-Zeilen gibt es nur in der Liste. Der Cursor steht dort zwar weiter auf einer
        # Zeile der (unsichtbaren) Liste - eine Taste, die etwas mit einer nicht
        # sichtbaren Zeile macht, ist aber keine Hilfe, sondern eine Falle.
        on_list = self._active_tab() == "tab-list"
        if action == "next_gap":
            return True if on_list and self._timesheet is not None else None
        if action in ("delete_manual", "duplicate_manual"):
            if not on_list:
                return None
            entry = self._cursor_entry()
            return None if entry is None or not entry.manual else True
        # "Details" und die manuelle Erfassung gibt es nur in der Listenansicht.
        if action in ("show_details", "manual_entry"):
            return on_list
        # Planung braucht einen geladenen Monat und gehoert zum Stundenzettel.
        if action == "forecast":
            return (
                True if self._timesheet is not None and self._active_tab() in (*_TIMESHEET_TABS, "tab-year") else None
            )
        return True

    def _active_tab(self) -> str:
        """Liefert die id des aktiven View-Tabs (oder '' wenn nicht ermittelbar)."""
        with contextlib.suppress(Exception):
            return self.query_one("#view-tabs", TabbedContent).active
        return ""

    def on_tabbed_content_tab_activated(self, event: TabbedContent.TabActivated) -> None:
        """Reiter gewechselt: Footer neu bewerten, Ansicht bei Bedarf laden.

        Die Ticket-Ansichten laden beim ersten Ansehen und nicht beim Start -
        ein Abruf kostet Minuten, und wer nur seinen Stundenzettel will, soll
        nicht darauf warten.
        """
        self.refresh_bindings()
        if self._active_tab() == "tab-year":
            self._ensure_year()
            self._show_year_summary()
            return
        if self._active_tab() == "tab-new":
            self._ensure_new()
            self._show_new_summary()
            return
        mode = self._board_mode()
        if mode is None:
            self.query_one("#summary-panel", SummaryPanel).refresh_timesheet()
            return
        self._ensure_board(mode)
        self._show_board_summary(mode)
        # Ohne Fokus taeten Pfeile und Enter nichts, bis man sich mit
        # Umschalt+TAB durch alle Filter bis zur Tabelle vorgearbeitet hat.
        self._board_widget(mode).focus_table()

    def on_data_table_row_highlighted(self, event: DataTable.RowHighlighted) -> None:
        """Footer neu bewerten - DEL gilt nur auf manuellen Zeilen."""
        self.refresh_bindings()

    def on_unmount(self) -> None:
        """Schliesst die SQLite-Verbindung der manuellen Eintraege."""
        self._manual_entries.close()

    async def _reconcile_with_cache(
        self,
        client: JiraClient,
        entries: list[WorklogEntry],
        first: date,
        last: date,
    ) -> list[WorklogEntry]:
        """Gleicht einen frischen Abruf mit dem Cache der abgeschlossenen Monate ab.

        Args:
            client: Der Jira-Client fuer die Sichtbarkeitsfrage.
            entries: Die frisch abgerufenen Eintraege, ohne manuelle Zeiten.
            first: Erster Tag des Zeitraums.
            last: Letzter Tag des Zeitraums.

        Returns:
            Die Eintraege samt der aus dem Cache geretteten.
        """
        result = await reconcile(entries, first, last, self._settings.cache_key, client.is_issue_visible)
        for rescue in result.rescued:
            self._write_log(
                t(
                    "log.cache_rescued",
                    month=f"{rescue.month:02d}/{rescue.year}",
                    count=len(rescue.tickets),
                    hours=f"{rescue.hours:.2f}".replace(".", ","),
                    tickets=", ".join(rescue.tickets),
                )
            )
            if rescue.unclear:
                self._write_log(t("log.cache_unclear", tickets=", ".join(rescue.unclear)))
        return result.entries

    def notify(self, message: str, *, markup: bool = False, **kwargs: Any) -> None:
        """Wie in Textual, aber immer ohne Markup.

        Meldungen nennen Namen, Titel und Pfade. Ein ``markup=True`` wird bewusst
        uebergangen: Screens und Widgets reichen es als Vorgabe von Textual durch.
        """
        super().notify(message, markup=False, **kwargs)

    def _write_log(self, message: str) -> None:
        """Schreibt eine Zeile ins Log-Panel; http(s)-URLs werden klickbar.

        Die Rohzeile wird gepuffert, damit das Log beim Umschalten der
        Anonymisierung neu (zensiert) gerendert werden kann.
        """
        self._log_lines.append(message)
        with contextlib.suppress(Exception):
            self.query_one("#log-panel", LogPanel).write_log(self._render_log_line(message))

    def _render_log_line(self, message: str) -> str:
        """Bereitet eine Log-Zeile auf.

        Im Anonymisierungs-Modus werden E-Mail- und Host-Adressen zensiert,
        anschliessend werden http(s)-URLs klickbar gemacht.
        """
        text = self._mask_sensitive(message) if self._anonymized else message
        # str(): linkify_urls ist untypisiert (Any) -> no-any-return vermeiden.
        return str(self.linkify_urls(text))

    def _mask_sensitive(self, message: str) -> str:
        """Ersetzt die Jira-Host-Adresse und E-Mail-Adressen durch Fakes."""
        masked = message
        host = self._settings.jira_host
        if host:
            masked = masked.replace(host, FAKE_HOST)
            # Host auch ohne Schema (z.B. nackte Domain) ersetzen.
            host_domain = host.split("://", 1)[-1].rstrip("/")
            fake_domain = FAKE_HOST.split("://", 1)[-1]
            if host_domain:
                masked = masked.replace(host_domain, fake_domain)
        for _, profile in profile_names(self._settings):
            masked = masked.replace(profile, "TicketProfiler")
        for name in sorted(self._member_names(), key=len, reverse=True):
            masked = masked.replace(name, self._display_person(name))
        for board in self._real_boards.values():
            for status in board.unknown_status if board is not None else ():
                masked = masked.replace(status, t("anonymous.status"))
        masked = _TICKET_KEY.sub("ABC-000", masked)
        # Alle E-Mail-aehnlichen Tokens auf einen Fake mappen (deckt die
        # konfigurierte Adresse UND evtl. weitere ab, z.B. in der JQL).
        masked = re.sub(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", FAKE_EMAIL, masked)
        return masked

    def _rerender_log(self) -> None:
        """Rendert das komplette Log aus dem Puffer neu.

        Wird beim Umschalten der Anonymisierung aufgerufen, damit auch bereits
        geschriebene Zeilen (E-Mail/Host) zensiert bzw. wieder gezeigt werden.
        """
        with contextlib.suppress(Exception):
            panel = self.query_one("#log-panel", LogPanel)
            panel.clear_log()
            for line in self._log_lines:
                panel.write_log(self._render_log_line(line))
