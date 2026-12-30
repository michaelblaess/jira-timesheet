"""Tabelle der Ticket-Ansichten "Meine Tickets" und "Meine Aktivitaeten".

Zeigt ein fertig aufbereitetes Board des Kerns an: Gruppen als Zwischen-
ueberschriften, darunter die Tickets. Das Widget rechnet nichts - es stellt
dar, was ``services.ticket_board`` geliefert hat, und filtert die Anzeige.

Sortierbar per Kopfzeilenklick, aber NUR INNERHALB einer Gruppe. Die
Reihenfolge des Kerns traegt eine Aussage (im Backlog etwa Fehler zuerst,
sonst das Aelteste oben) - deshalb war die Sortierung anfangs ganz gesperrt.
Michael hat am 11.08.2026 den besseren Schnitt genannt: wer nach Titel
sortiert, will die Liste durchsehen, nicht die Gliederung aufloesen. Ein
dritter Klick stellt die Vorgabe des Kerns wieder her.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

from rich.text import Text
from textual import events
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.message import Message
from textual.widgets import Button, Checkbox, DataTable, Input, Select, Static

from ticketprofiler_tui.i18n import format_number, t
from ticketprofiler_tui.services.ticket_board import Board, Group, Marker, Role, Ticket
from ticketprofiler_tui.services.ticket_board_loader import MODE_RELEVANT, MODE_TEAM
from ticketprofiler_tui.widgets.resizable_data_table import ResizableDataTable

# Reihenfolge und i18n-Schluessel der Spalten.
_COLUMNS: tuple[tuple[str, str], ...] = (
    ("key", "board.col.ticket"),
    ("status", "board.col.status"),
    ("priority", "board.col.priority"),
    ("type", "board.col.type"),
    ("idle", "board.col.idle"),
    ("markers", "board.col.markers"),
    ("assignee", "board.col.assignee"),
    ("summary", "board.col.summary"),
)

# Der Titel fuellt die restliche Breite, bis der Benutzer ihn selbst zieht.
_MIN_SUMMARY_WIDTH = 20

# Zeichen vor einer Gruppenueberschrift. Es steht fuer eine aufgeklappte
# Gruppe wie im Baum der Qt-Fassung - hier ist nichts zuklappbar, aber das
# Zeichen macht die Ueberschrift auf einen Blick als solche erkennbar.
_GROUP_MARK = "▼"

# Zeichen einer zugeklappten Gruppe. Dasselbe Paar wie im Baum der Qt-Fassung.
_GROUP_MARK_CLOSED = "▶"

# Fragezeichen hinter dem Gruppentitel. Der Hinweis dazu haengt am Tooltip -
# in der Titel-Spalte gelesen wirkte er wie der Titel des ersten Tickets.
_GROUP_HELP = " (?)"

# Diese Gruppe startet zugeklappt. Was fertig ist, muss nicht den halben
# Bildschirm fuellen - bei einem gemessenen Bestand waren es 24 von 54 Zeilen.
_COLLAPSED_BY_DEFAULT: tuple[Role, ...] = (Role.DONE,)

# Einrueckung der Ticketzeilen unter ihrer Gruppe. Ohne sie stehen
# Ueberschrift und Tickets buendig untereinander, und die Gliederung ist
# nur noch an der Schriftstaerke zu erkennen.
_TICKET_INDENT = "  "

# Ueberschriften der Gruppen. Bewusst kurz: der Titel steht in der ersten
# Spalte und bestimmt damit deren Breite - eine ausgeschriebene Anweisung wie
# "zurueckgeben, nicht bearbeiten" haette die Ticket-Spalte auf das Dreifache
# aufgeblasen. Die Anweisung steht deshalb daneben in der Titel-Spalte, wo
# ohnehin Platz ist, und geht dadurch nicht verloren.
_GROUP_KEYS: dict[Role, str] = {
    Role.ACTIVE: "board.group.active",
    Role.ACCEPTANCE: "board.group.acceptance",
    Role.BACKLOG: "board.group.backlog",
    Role.HANDBACK: "board.group.handback",
    Role.CLOSING: "board.group.closing",
    Role.DONE: "board.group.done",
    Role.UNKNOWN: "board.group.unknown",
}

# Beschriftung der Merkmale. Kurz, damit die Spalte schmal bleibt.
_MARKER_KEYS: dict[Marker, str] = {
    Marker.PILE_OF_SHAME: "board.marker.pile_of_shame",
    Marker.HANDBACK: "board.marker.handback",
    Marker.STALE: "board.marker.stale",
    Marker.HIGH_PRIORITY: "board.marker.high_priority",
    Marker.ACCEPTANCE: "board.marker.acceptance",
    Marker.BLOCKED: "board.marker.blocked",
}

# Merkmale, die auf eine Unterlassung zeigen, werden rot gesetzt. Die
# uebrigen sind Hinweise und bleiben ruhig - faerbt man alles ein, faellt
# nichts mehr auf.
_URGENT_MARKERS = (Marker.PILE_OF_SHAME, Marker.STALE, Marker.HIGH_PRIORITY)

# Sortierschluessel je Spalte. Nur Spalten mit Eintrag sind klickbar - die
# Merkmalspalte etwa traegt eine Menge und hat keine sinnvolle Ordnung.
#
# Sortiert wird ausschliesslich INNERHALB einer Gruppe. Wer nach Titel
# sortiert, will die Liste durchsehen, nicht die Gliederung aufloesen - und
# ohne Gruppen waere die Ansicht nur noch eine Liste.
_SORT_KEYS: dict[str, Any] = {
    "key": lambda ticket: ticket.key,
    "status": lambda ticket: ticket.status.casefold(),
    "priority": lambda ticket: ticket.priority_rank,
    "type": lambda ticket: ticket.issue_type.casefold(),
    "idle": lambda ticket: ticket.idle_workdays,
    "assignee": lambda ticket: ticket.assignee.casefold(),
    "summary": lambda ticket: ticket.summary.casefold(),
}

# Sortier-Indikator-Pfeile, dieselbe Konvention wie in der Stundenliste.
_ARROW_ASC = " ▲"
_ARROW_DESC = " ▼"

# Wert des Statusfilters fuer "alle". Leer waere mehrdeutig, weil ein Ticket
# tatsaechlich einen leeren Status haben kann.
_ALL_STATUS = "\x00alle"

# Platzhalter im Personenfilter, solange die Merkliste leer ist. Textual lehnt
# ein Auswahlfeld ohne Optionen ab, wenn es keinen Leerwert haben darf - und das
# Feld muss auch leer schon existieren, damit es sich spaeter fuellen laesst.
_NO_MEMBER = "\x00niemand"

# Wert des Gast-Eintrags im Personenfilter: eine Person, die ueber einen
# Personen-Link kam und nicht auf der Merkliste steht. Kein Name - ein Gast
# kann genauso heissen wie jemand auf der Liste. Das Nullzeichen vorn haelt
# ihn wie die Platzhalter oben von echten Namen fern.
_GUEST = chr(0) + "gast"

# Wert des Bearbeiterfilters fuer "alle". Wie beim Status: leer waere
# mehrdeutig, denn ein Ticket kann tatsaechlich ohne Bearbeiter dastehen.
_ALL_ASSIGNEES = "\x00alle-bearbeiter"

# Wert fuer die Tickets ohne Bearbeiter. Genau die will man in "Meine
# Aktivitaeten" oft sehen - sie sind der Grund, warum ein Filter ueber das
# Suchfeld hier nicht ausreicht.
_NO_ASSIGNEE = "\x00ohne-bearbeiter"


class TicketBoardTable(Vertical):
    """Zeigt ein Board mit Gruppen, Filterleiste und Ticketzeilen."""

    class TicketSelected(Message):
        """Enter auf einer Ticketzeile."""

        def __init__(self, ticket: Ticket | None) -> None:
            super().__init__()
            self.ticket = ticket

    class TicketRightClicked(Message):
        """Rechtsklick auf eine Zeile - der Host oeffnet das Kontextmenue."""

        def __init__(self, screen_x: int, screen_y: int, ticket: Ticket | None) -> None:
            super().__init__()
            self.screen_x = screen_x
            self.screen_y = screen_y
            self.ticket = ticket

    class MemberChanged(Message):
        """In der Ansicht "Mein Team" wurde eine andere Person gewaehlt."""

        def __init__(self, name: str) -> None:
            super().__init__()
            self.name = name

    class GuestAddRequested(Message):
        """Der Gast im Personenfilter soll dauerhaft auf die Merkliste."""

    DEFAULT_CSS = """
    TicketBoardTable {
        height: 1fr;
    }

    TicketBoardTable .board-filter-bar {
        height: auto;
        padding: 0 1;
    }

    TicketBoardTable .board-filter-label {
        width: auto;
        padding: 1 1 0 0;
    }

    TicketBoardTable Select {
        width: 2fr;
        min-width: 12;
        max-width: 32;
    }

    TicketBoardTable Input {
        width: 1fr;
        min-width: 12;
    }

    TicketBoardTable Checkbox {
        width: auto;
    }

    TicketBoardTable .board-add-guest {
        display: none;
        width: auto;
        min-width: 0;
    }

    TicketBoardTable .board-add-guest.-visible {
        display: block;
    }

    TicketBoardTable .board-hint {
        height: auto;
        padding: 0 1;
        color: $text-muted;
    }

    TicketBoardTable DataTable {
        height: 1fr;
    }
    """

    def __init__(
        self,
        mode: str,
        jira_host: str = "",
        members: Sequence[str] = (),
        **kwargs: Any,
    ) -> None:
        """Baut die Ansicht.

        Args:
            mode:
                Kennung der Ansicht, wandert in die Widget-Ids.
            jira_host:
                Basis-URL fuer die Ticket-Verweise.
            members:
                Namen der Merkliste. Nur wenn hier etwas steht, erscheint das
                Auswahlfeld fuer die Person - in den eigenen Ansichten gibt es
                nichts auszuwaehlen.
        """
        super().__init__(**kwargs)
        self._mode = mode
        self._members = list(members)
        self._person_label: Callable[[str], str] = str
        # Ob es ueberhaupt einen Personenfilter gibt, entscheidet die Ansicht
        # und nicht der Inhalt der Merkliste - sonst fehlt das Feld genau
        # dann, wenn die Liste erst noch gefuellt wird.
        self._has_member_filter = mode == MODE_TEAM
        # Zuletzt gemeldete Person. Trennt die Erstbelegung des Auswahlfelds
        # von einer echten Auswahl durch den Benutzer.
        self._selected_member = self._members[0] if self._members else ""
        # Name des Gasts im Personenfilter, leer ohne Gast.
        self._guest = ""
        self._jira_host = jira_host.rstrip("/")
        self._board: Board | None = None
        self._status = _ALL_STATUS
        # Bearbeiterfilter nur dort, wo Tickets mehrerer Personen zusammen
        # stehen. In "Meine Tickets" ist der Bearbeiter immer derselbe, und in
        # "Mein Team" waehlt schon das Feld darueber die Person aus.
        self._has_assignee_filter = mode == MODE_RELEVANT
        self._assignee = _ALL_ASSIGNEES
        self._actionable_only = False
        self._filter_text = ""
        # Ticket je Zeilenschluessel; Gruppenzeilen fehlen hier bewusst.
        self._row_tickets: dict[str, Ticket] = {}
        self._col_keys: list[Any] = []
        # Zugeklappte Gruppen. Zeilenschluessel je Gruppenzeile, damit ein
        # Klick auf die Ueberschrift sie wiederfindet.
        self._collapsed: set[Role] = set(_COLLAPSED_BY_DEFAULT)
        self._row_groups: dict[str, Role] = {}
        # Sortierung INNERHALB der Gruppen. Die Gruppenreihenfolge selbst
        # bleibt unberuehrt - sie traegt die Aussage der Ansicht.
        self._sort_col: str = ""
        self._sort_desc: bool = False

    # --- Aufbau ---------------------------------------------------------

    def compose(self) -> ComposeResult:
        """Filterleiste, Hinweiszeile und Tabelle."""
        with Horizontal(classes="board-filter-bar"):
            if self._has_member_filter:
                # Vor dem Statusfilter: die Person bestimmt, WAS gefiltert
                # wird - der Status nur, wie daraus ausgewaehlt wird.
                #
                # Das Feld entsteht IMMER, auch bei leerer Merkliste. Es nur
                # bei vorhandenen Namen zu bauen war ein Fehler: wer die
                # Merkliste erst in den Einstellungen anlegt, bekaeme es bis
                # zum naechsten Programmstart nicht zu sehen - ein spaeteres
                # set_members findet dann nichts vor, das es fuellen koennte.
                yield Static(t("board.filter.member"), classes="board-filter-label")
                yield Select[str](
                    self._member_options(),
                    value=self._members[0] if self._members else _NO_MEMBER,
                    allow_blank=False,
                    id=f"board-member-{self._mode}",
                )
                # Nur sichtbar, solange ein Gast gewaehlt ist.
                yield Button(
                    t("board.add_guest"),
                    id=f"board-add-guest-{self._mode}",
                    classes="board-add-guest",
                )
            yield Static(t("board.filter.status"), classes="board-filter-label")
            yield Select[str](
                [(t("board.filter.all"), _ALL_STATUS)],
                value=_ALL_STATUS,
                allow_blank=False,
                id=f"board-status-{self._mode}",
            )
            if self._has_assignee_filter:
                # Hinter dem Status: beide waehlen aus demselben Bestand aus,
                # und der Status ist der haeufiger benutzte von beiden.
                yield Static(t("board.filter.assignee"), classes="board-filter-label")
                yield Select[str](
                    [(t("board.filter.all"), _ALL_ASSIGNEES)],
                    value=_ALL_ASSIGNEES,
                    allow_blank=False,
                    id=f"board-assignee-{self._mode}",
                )
            yield Checkbox(
                t("board.filter.actionable"),
                value=False,
                id=f"board-actionable-{self._mode}",
            )
            yield Input(
                placeholder=t("board.filter.search"),
                id=f"board-search-{self._mode}",
            )
        yield Static("", classes="board-hint", id=f"board-hint-{self._mode}", markup=False)
        table = ResizableDataTable(
            id=f"board-data-{self._mode}",
            cursor_type="row",
            zebra_stripes=False,
        )
        # Klicks laufen ueber CellClicked
        table.click_selects = False
        yield table

    def on_mount(self) -> None:
        """Legt die Spalten an."""
        table = self.query_one(f"#board-data-{self._mode}", ResizableDataTable)
        self._col_keys = table.add_columns(*(t(key) for _, key in _COLUMNS))
        summary_index = [key for key, _ in _COLUMNS].index("summary")
        table.set_flex_column(self._col_keys[summary_index], min_width=_MIN_SUMMARY_WIDTH)

    # --- Fuellen --------------------------------------------------------

    @property
    def board(self) -> Board | None:
        """Das zuletzt gesetzte Board, oder None."""
        return self._board

    def set_board(self, board: Board | None) -> None:
        """Uebernimmt ein neues Board und baut die Tabelle neu auf."""
        self._board = board
        self._sync_status_options()
        self._sync_assignee_options()
        self._refresh()

    def set_jira_host(self, host: str) -> None:
        """Aendert die Basis-URL der Ticket-Verweise."""
        self._jira_host = host.rstrip("/")
        self._refresh()

    def show_message(self, message: str) -> None:
        """Zeigt einen Hinweis statt einer Tabelle.

        Ein Abruf kann eine Minute dauern. Eine leere Flaeche ohne jedes
        Lebenszeichen sieht in dieser Zeit aus wie ein Absturz.
        """
        self._board = None
        self._row_tickets.clear()
        table = self.query_one(f"#board-data-{self._mode}", DataTable)
        table.clear()
        self._set_hint(message)

    # --- Filter ---------------------------------------------------------

    def _sync_status_options(self) -> None:
        """Fuellt den Statusfilter mit den tatsaechlich vorkommenden Werten.

        Eine feste Liste ginge nicht: welche Status es gibt, weiss erst die
        Antwort. Ein zuvor gewaehlter Status bleibt erhalten, solange er noch
        vorkommt - sonst faellt die Auswahl auf "alle" zurueck.
        """
        select = self.query_one(f"#board-status-{self._mode}", Select)
        names = sorted({ticket.status for ticket in self._tickets() if ticket.status})
        options = [(t("board.filter.all"), _ALL_STATUS)] + [(name, name) for name in names]
        select.set_options(options)
        if self._status not in {value for _label, value in options}:
            self._status = _ALL_STATUS
        select.value = self._status

    def _sync_assignee_options(self) -> None:
        """Fuellt den Bearbeiterfilter mit den tatsaechlich vorkommenden Namen.

        Wie beim Status kommt die Liste aus der Antwort und nicht aus einer
        festen Aufzaehlung. Tickets ohne Bearbeiter bekommen einen eigenen
        Eintrag - sie sind in "Meine Aktivitaeten" das Interessante, ueber ein
        Suchfeld aber gar nicht zu treffen.

        Der Eintrag "ohne Bearbeiter" erscheint nur, wenn es solche Tickets
        gibt. Ein Filter, der garantiert nichts findet, hilft niemandem.
        """
        if not self._has_assignee_filter:
            return
        select = self.query_one(f"#board-assignee-{self._mode}", Select)
        tickets = self._tickets()
        names = sorted({ticket.assignee for ticket in tickets if ticket.assignee})
        options = [(t("board.filter.all"), _ALL_ASSIGNEES)] + [(name, name) for name in names]
        if any(not ticket.assignee for ticket in tickets):
            options.append((t("board.filter.no_assignee"), _NO_ASSIGNEE))
        select.set_options(options)
        if self._assignee not in {value for _label, value in options}:
            self._assignee = _ALL_ASSIGNEES
        select.value = self._assignee

    def _tickets(self) -> list[Ticket]:
        """Alle Tickets des Boards, ungefiltert."""
        return list(self._board.tickets) if self._board is not None else []

    def _visible_groups(self) -> list[Group]:
        """Die Gruppen nach Anwendung aller Filter, leere fallen weg."""
        if self._board is None:
            return []
        needle = self._filter_text.strip().casefold()
        groups: list[Group] = []
        for group in self._board.groups:
            tickets = [ticket for ticket in group.tickets if self._matches(ticket, needle)]
            if tickets:
                groups.append(Group(role=group.role, tickets=tickets))
        return groups

    def _matches(self, ticket: Ticket, needle: str) -> bool:
        """Prueft ein Ticket gegen alle Filter."""
        if self._status != _ALL_STATUS and ticket.status != self._status:
            return False
        if not self._assignee_matches(ticket):
            return False
        if self._actionable_only and not ticket.markers:
            return False
        return not (needle and needle not in f"{ticket.key} {ticket.summary}".casefold())

    def _assignee_matches(self, ticket: Ticket) -> bool:
        """Prueft ein Ticket gegen den Bearbeiterfilter.

        Args:
            ticket: Das zu pruefende Ticket.

        Returns:
            True, wenn das Ticket sichtbar bleiben soll.
        """

        if self._assignee == _ALL_ASSIGNEES:
            return True
        if self._assignee == _NO_ASSIGNEE:
            return not ticket.assignee
        return ticket.assignee == self._assignee

    def on_select_changed(self, event: Select.Changed) -> None:
        """Status-, Bearbeiter- oder Personenfilter geaendert."""
        if event.select.id == f"board-member-{self._mode}":
            event.stop()
            # Beim Neubelegen (erst die Optionen, dann der Wert) meldet Textual
            # auch den Zwischenstand. Er kommt erst an, wenn schon der
            # endgueltige Wert steht, und gilt dann nicht mehr.
            if str(event.value) != str(event.select.value):
                return
            name = "" if str(event.value) == _NO_MEMBER else str(event.value)
            # Textual meldet auch die Erstbelegung beim Aufbau als Aenderung.
            # Ungefiltert wuerde das beim ersten Oeffnen des Reiters einen
            # zweiten Abruf ausloesen - und einer kostet Minuten.
            if name == self._selected_member:
                return
            self._selected_member = name
            self._sync_guest_button()
            # Eine andere Person heisst ein anderer Bestand, nicht eine
            # andere Sicht auf denselben. Das Nachladen macht die Anwendung.
            self.post_message(self.MemberChanged("" if name == _GUEST else name))
            return
        if event.select.id == f"board-assignee-{self._mode}":
            event.stop()
            self._assignee = str(event.value)
            self._refresh()
            return
        if event.select.id != f"board-status-{self._mode}":
            return
        event.stop()
        self._status = str(event.value)
        self._refresh()

    def set_person_labels(self, label: Callable[[str], str]) -> None:
        """Setzt die Beschriftung der Personen neu - im Screenshot-Modus ohne echte Namen."""
        self._person_label = label
        self.set_members(self._members)

    def focus_table(self) -> None:
        """Setzt den Fokus auf die Tabelle, damit Pfeile und Enter sofort wirken."""
        self.query_one(f"#board-data-{self._mode}", DataTable).focus()

    def on_key(self, event: events.Key) -> None:
        """Escape im Suchfeld gibt den Fokus zurueck an die Tabelle."""
        if event.key == "escape" and self.query_one(f"#board-search-{self._mode}", Input).has_focus:
            event.stop()
            self.focus_table()

    def _member_options(self) -> list[tuple[str, str]]:
        """Optionen des Personenfilters: die Merkliste, dahinter ein Gast.

        Ohne beides steht ein Platzhalter darin.
        """
        options = [(self._person_label(name), name) for name in self._members]
        if self._guest:
            options.append((t("board.filter.guest", name=self._person_label(self._guest)), _GUEST))
        return options or [(t("board.filter.no_member"), _NO_MEMBER)]

    def _member_select(self) -> Select[str] | None:
        """Das Personen-Auswahlfeld, None vor dem Aufbau oder ohne Personenfilter."""
        try:
            return self.query_one(f"#board-member-{self._mode}", Select)
        except Exception:  # noqa: BLE001 - diese Ansicht hat keinen Filter
            return None

    @property
    def member(self) -> str:
        """Name der gewaehlten Person der Merkliste, leer ohne Auswahl oder bei einem Gast."""
        if not self._members:
            return ""
        select = self._member_select()
        if select is None:
            return self._members[0]
        gewaehlt = str(select.value)
        return "" if gewaehlt in (_NO_MEMBER, _GUEST) else gewaehlt

    @property
    def guest(self) -> str:
        """Name des Gasts, leer ohne Gast."""
        return self._guest

    @property
    def guest_selected(self) -> bool:
        """True, wenn im Personenfilter der Gast gewaehlt ist."""
        select = self._member_select()
        return bool(self._guest) and select is not None and str(select.value) == _GUEST

    def set_members(self, members: Sequence[str]) -> None:
        """Uebernimmt eine geaenderte Merkliste ins Auswahlfeld.

        Die zuvor gewaehlte Person bleibt stehen, solange es sie noch gibt -
        sonst ruecken die Einstellungen den Blick unbemerkt auf jemand
        anderen. Ein gewaehlter Gast bleibt ebenso gewaehlt.
        """
        vorher = self.member
        gast_gewaehlt = self.guest_selected
        self._members = list(members)
        select = self._member_select()
        if select is None:
            return
        select.set_options(self._member_options())
        if gast_gewaehlt or (self._guest and not self._members):
            self._select(select, _GUEST)
        elif not self._members:
            self._select(select, _NO_MEMBER)
        else:
            self._select(select, vorher if vorher in self._members else self._members[0])

    def show_guest(self, name: str) -> None:
        """Waehlt eine Person, die nicht auf der Merkliste steht.

        Meldet keine Aenderung - die Anwendung laedt selbst nach.

        Args:
            name:
                Anzeigename der Person, wie Jira ihn liefert.
        """
        self._guest = name
        select = self._member_select()
        if select is None:
            return
        select.set_options(self._member_options())
        self._select(select, _GUEST)

    def clear_guest(self) -> None:
        """Nimmt den Gast aus dem Personenfilter.

        War er gewaehlt, rueckt die Auswahl still auf den ersten Eintrag der
        Merkliste. Die Anwendung waehlt danach selbst, wen sie zeigen will.
        """
        if not self._guest:
            return
        vorher = self.member
        self._guest = ""
        select = self._member_select()
        if select is None:
            return
        select.set_options(self._member_options())
        if not self._members:
            self._select(select, _NO_MEMBER)
        else:
            self._select(select, vorher if vorher in self._members else self._members[0])

    def select_member(self, name: str) -> None:
        """Waehlt eine Person der Merkliste, ohne eine Aenderung zu melden.

        Args:
            name:
                Anzeigename aus der Merkliste. Ein unbekannter Name aendert nichts.
        """
        select = self._member_select()
        if select is None or name not in self._members:
            return
        self._select(select, name)

    def _select(self, select: Select[str], value: str) -> None:
        """Setzt den Personenfilter, ohne dass MemberChanged ausgeloest wird."""
        # Erst merken, dann setzen: on_select_changed vergleicht mit diesem
        # Wert und schweigt, wenn er schon stimmt.
        self._selected_member = "" if value == _NO_MEMBER else value
        select.value = value
        self._sync_guest_button()

    def _sync_guest_button(self) -> None:
        """Zeigt den Knopf "Zur Merkliste hinzufuegen" nur bei gewaehltem Gast."""
        for button in self.query(f"#board-add-guest-{self._mode}").results(Button):
            button.set_class(self.guest_selected, "-visible")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Knopf "Zur Merkliste hinzufuegen"."""
        if event.button.id != f"board-add-guest-{self._mode}":
            return
        event.stop()
        self.post_message(self.GuestAddRequested())

    def on_checkbox_changed(self, event: Checkbox.Changed) -> None:
        """Schalter "nur mit Handlungsbedarf" geaendert."""
        if event.checkbox.id != f"board-actionable-{self._mode}":
            return
        event.stop()
        self._actionable_only = bool(event.value)
        self._refresh()

    def on_input_changed(self, event: Input.Changed) -> None:
        """Suchtext geaendert."""
        if event.input.id != f"board-search-{self._mode}":
            return
        event.stop()
        self._filter_text = event.value
        self._refresh()

    def focus_search(self) -> None:
        """Setzt den Fokus ins Suchfeld."""
        self.query_one(f"#board-search-{self._mode}", Input).focus()

    # --- Zeilen ---------------------------------------------------------

    def _refresh(self) -> None:
        """Baut die Tabelle aus dem gespeicherten Board neu auf."""
        try:
            table = self.query_one(f"#board-data-{self._mode}", DataTable)
        except Exception:
            # Vor dem Einhaengen gibt es noch keine Tabelle - das Board ist
            # gespeichert und wird beim naechsten Aufbau gezeichnet.
            return
        table.clear()
        self._row_tickets.clear()
        self._row_groups.clear()
        if self._board is None:
            return

        groups = self._visible_groups()
        row_index = 0
        for position, group in enumerate(groups):
            row_index = self._render_group(table, group, row_index, first=position == 0)
        self._set_hint(self._hint_text(groups))

    def _render_group(
        self,
        table: DataTable[Any],
        group: Group,
        row_index: int,
        first: bool,
    ) -> int:
        """Schreibt eine Gruppenzeile und ihre Tickets.

        Args:
            table:
                Die zu fuellende Tabelle.
            group:
                Die Gruppe mit ihren bereits gefilterten Tickets.
            row_index:
                Fortlaufender Zeilenzaehler, dient als Zeilenschluessel.
            first:
                True fuer die erste Gruppe - sie bekommt keine Leerzeile
                davor, sonst begaenne die Tabelle mit einer Luecke.

        Returns:
            Der naechste freie Zeilenzaehler.
        """
        # Eine Leerzeile trennt die Gruppen. Ohne sie laufen zwanzig Zeilen
        # Tickets und die naechste Ueberschrift ineinander - im Terminal gibt
        # es keine Linien und keine Einrueckung, die das sonst leisten.
        if not first:
            table.add_row(*(Text("") for _ in _COLUMNS), key=str(row_index))
            row_index += 1

        zu = group.role in self._collapsed
        mark = _GROUP_MARK_CLOSED if zu else _GROUP_MARK
        title = Text(f"{mark} {t(_GROUP_KEYS[group.role])} ({group.count})", style="bold")
        # Das Fragezeichen traegt den Hinweis als Tooltip. Frueher stand der
        # Text in der Titel-Spalte und las sich dort wie der Titel des ersten
        # Tickets - "es wird gerade gearbeitet" als Ticketueberschrift.
        title.append(_GROUP_HELP, style="bold cyan")

        gruppen_key = str(row_index)
        self._row_groups[gruppen_key] = group.role
        cells: list[Any] = [title]
        cells.extend(Text("") for _ in _COLUMNS[1:])
        table.add_row(*cells, key=gruppen_key)
        row_index += 1

        if zu:
            return row_index

        for ticket in self._sorted(group.tickets):
            key = str(row_index)
            self._row_tickets[key] = ticket
            table.add_row(*self._cells(ticket), key=key)
            row_index += 1
        return row_index

    def _sorted(self, tickets: Sequence[Ticket]) -> list[Ticket]:
        """Sortiert die Tickets EINER Gruppe.

        Ohne gewaehlte Spalte bleibt die Reihenfolge des Kerns - sie traegt
        eine Aussage (im Backlog etwa Fehler zuerst, sonst das Aelteste oben).
        Ein Klick auf einen Spaltenkopf ordnet nur innerhalb der Gruppen um,
        nie ueber sie hinweg: die Gruppierung ist die eigentliche Auskunft
        der Ansicht.
        """
        schluessel = _SORT_KEYS.get(self._sort_col)
        if schluessel is None:
            return list(tickets)
        return sorted(tickets, key=schluessel, reverse=self._sort_desc)

    def _cells(self, ticket: Ticket) -> list[Any]:
        """Baut die Zellen einer Ticketzeile."""
        urgent = any(ticket.has(marker) for marker in _URGENT_MARKERS)
        style = "red" if urgent else ""

        # Die Einrueckung gehoert zum Text und nicht zum Stil: eine DataTable
        # kennt keine Ebenen, nur Zellen.
        key_text = Text(_TICKET_INDENT, style=style)
        if self._jira_host and ticket.key:
            key_text.append(
                ticket.key,
                style=f"{style} link {self._jira_host}/browse/{ticket.key}".strip(),
            )
        else:
            key_text.append(ticket.key, style=style)

        return [
            key_text,
            Text(ticket.status, style=style),
            Text(ticket.priority, style=style),
            Text(ticket.issue_type, style=style),
            Text(format_number(ticket.idle_workdays, decimals=0), style=style, justify="right"),
            self._marker_text(ticket),
            Text(ticket.assignee, no_wrap=True, overflow="ellipsis", end="", style=style),
            Text(ticket.summary, no_wrap=True, overflow="ellipsis", end="", style=style),
        ]

    @staticmethod
    def _marker_text(ticket: Ticket) -> Text:
        """Setzt die Merkmale eines Tickets zusammen."""
        if not ticket.markers:
            return Text("")
        parts = [t(_MARKER_KEYS[marker]) for marker in ticket.markers if marker in _MARKER_KEYS]
        urgent = any(marker in _URGENT_MARKERS for marker in ticket.markers)
        return Text(", ".join(parts), style="red" if urgent else "yellow")

    def _hint_text(self, groups: list[Group]) -> str:
        """Zeile unter der Filterleiste: Trefferzahl bzw. Fehlanzeige."""
        shown = sum(group.count for group in groups)
        total = len(self._tickets())
        if total == 0:
            return t("board.hint.empty")
        if shown == total:
            return t("board.hint.count", count=total)
        return t("board.hint.filtered", shown=shown, total=total)

    def _set_hint(self, text: str) -> None:
        """Schreibt die Hinweiszeile."""
        try:
            self.query_one(f"#board-hint-{self._mode}", Static).update(text)
        except Exception:
            return

    # --- Auswahl --------------------------------------------------------

    def current_ticket(self) -> Ticket | None:
        """Das Ticket unter dem Zeilenzeiger, None auf einer Gruppenzeile."""
        try:
            table = self.query_one(f"#board-data-{self._mode}", DataTable)
            row_key, _ = table.coordinate_to_cell_key(table.cursor_coordinate)
        except Exception:
            return None
        return self._row_tickets.get(str(row_key.value))

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        """Enter auf einer Zeile - Ticket oeffnen oder Gruppe umschalten."""
        event.stop()
        key = str(event.row_key.value)
        rolle = self._row_groups.get(key)
        if rolle is not None:
            self._toggle_group(rolle)
            return
        self.post_message(self.TicketSelected(self._row_tickets.get(key)))

    def on_resizable_data_table_cell_clicked(self, event: ResizableDataTable.CellClicked) -> None:
        """Klick auf die Ticketnummer oeffnet, Klick auf eine Gruppe klappt.

        Textuals DataTable meldet einen Klick erst beim ZWEITEN Mal auf
        dieselbe Zelle - der erste verschiebt nur den Zeilenzeiger. Eine
        unterstrichene Ticketnummer, die auf den ersten Klick nichts tut, ist
        aber genau die Enttaeuschung, die Michael am 11.08.2026 gemeldet hat.

        Nur die Nummern-Spalte oeffnet. Ein Klick in die uebrigen Spalten
        setzt weiterhin bloss den Zeilenzeiger - sonst startet jeder Versuch,
        eine Zeile auszuwaehlen, den Browser.
        """
        event.stop()
        try:
            table = self.query_one(f"#board-data-{self._mode}", DataTable)
            row_key = table.ordered_rows[event.row_index].key
        except Exception:  # noqa: BLE001 - Klick daneben oder leere Tabelle
            return

        key = str(row_key.value)
        rolle = self._row_groups.get(key)
        if rolle is not None:
            self._toggle_group(rolle)
            return

        ticket = self._row_tickets.get(key)
        if ticket is not None and event.column_index == 0:
            self.post_message(self.TicketSelected(ticket))

    def on_mouse_move(self, event: events.MouseMove) -> None:
        """Zeigt den Gruppenhinweis als Tooltip, solange die Maus darauf steht.

        Eine DataTable kennt keine Tooltips je Zelle. Der Tooltip haengt
        deshalb am Widget und wird beim Ueberfahren gesetzt beziehungsweise
        geloescht - fuer den Benutzer ist das nicht zu unterscheiden.
        """
        try:
            table = self.query_one(f"#board-data-{self._mode}", DataTable)
        except Exception:  # noqa: BLE001 - vor dem Aufbau gibt es sie nicht
            return

        rolle: Role | None = None
        zeile = event.style.meta.get("row") if event.style else None
        if isinstance(zeile, int) and zeile >= 0:
            try:
                row_key = table.ordered_rows[zeile].key
                rolle = self._row_groups.get(str(row_key.value))
            except (IndexError, AttributeError):
                rolle = None

        hinweis = t(f"{_GROUP_KEYS[rolle]}_hint") if rolle is not None else None
        if table.tooltip != hinweis:
            table.tooltip = hinweis

    def _toggle_group(self, role: Role) -> None:
        """Klappt eine Gruppe auf oder zu und zeichnet neu."""
        if role in self._collapsed:
            self._collapsed.discard(role)
        else:
            self._collapsed.add(role)
        self._refresh()

    def on_data_table_header_selected(self, event: DataTable.HeaderSelected) -> None:
        """Klick auf einen Spaltenkopf sortiert innerhalb der Gruppen.

        Erster Klick auf eine Spalte: aufsteigend. Zweiter auf dieselbe:
        absteigend. Ein dritter stellt die Reihenfolge des Kerns wieder her -
        die ist keine Willkuer, sondern die Vorgabe der Ansicht, und ohne
        Rueckweg waere sie nach dem ersten Klick unerreichbar.
        """
        event.stop()
        try:
            spalte = _COLUMNS[self._col_keys.index(event.column_key)][0]
        except (ValueError, IndexError):
            return
        if spalte not in _SORT_KEYS:
            return

        if spalte != self._sort_col:
            self._sort_col, self._sort_desc = spalte, False
        elif not self._sort_desc:
            self._sort_desc = True
        else:
            self._sort_col, self._sort_desc = "", False
        self._update_sort_indicator()
        self._refresh()

    def _update_sort_indicator(self) -> None:
        """Haengt den Pfeil an den Kopf der aktiven Sortierspalte."""
        try:
            table = self.query_one(f"#board-data-{self._mode}", DataTable)
        except Exception:  # noqa: BLE001 - vor dem Aufbau gibt es sie nicht
            return
        pfeil = _ARROW_DESC if self._sort_desc else _ARROW_ASC
        for index, (spalte, label) in enumerate(_COLUMNS):
            if index >= len(self._col_keys):
                break
            beschriftung = t(label)
            if spalte == self._sort_col:
                beschriftung = f"{beschriftung}{pfeil}"
            table.columns[self._col_keys[index]].label = Text(beschriftung)

    def on_resizable_data_table_right_clicked(self, event: ResizableDataTable.RightClicked) -> None:
        """Reicht den Rechtsklick mit dem Ticket der Zeile weiter."""
        event.stop()
        ticket = None
        if event.row_index >= 0:
            table = self.query_one(f"#board-data-{self._mode}", DataTable)
            try:
                row_key = table.ordered_rows[event.row_index].key
                ticket = self._row_tickets.get(str(row_key.value))
            except (IndexError, AttributeError):
                ticket = None
        self.post_message(self.TicketRightClicked(event.screen_x, event.screen_y, ticket))
