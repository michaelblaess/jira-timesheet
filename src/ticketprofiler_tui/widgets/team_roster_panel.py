"""Pflege der Merkliste "Mein Team" in den Einstellungen.

Gesucht wird ueber den Namen, nicht ueber die Mailadresse. Der Grund steht in
services.team: von 63 vermessenen Personen gaben nur 46 eine Adresse heraus,
und ausgerechnet das Konto mit der meisten Arbeit gehoerte zu denen, die
keine zeigen.

Die Trefferliste fuehrt deshalb zwei Spalten, die woanders fehlen: die Zahl
der offenen Tickets und den Zeitpunkt der juengsten Aenderung. Erst beide
zusammen machen die Auswahl entscheidbar, wenn eine Person mehrere Konten
fuehrt - das aktuelle ist NICHT zwingend das groesste.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable

from rich.text import Text
from textual import on, work
from textual.containers import Horizontal, Vertical
from textual.widgets import Button, DataTable, Input, Label, Select, Static

from ticketprofiler_tui.i18n import t
from ticketprofiler_tui.services.jira_client import JiraClient, JiraClientError
from ticketprofiler_tui.services.team import (
    AccountCandidate,
    Roster,
    from_storage,
    merge_accounts,
    parse_search,
    sort_candidates,
    to_storage,
    with_last_touch,
)
from ticketprofiler_tui.services.ticket_board import assigned_jql, last_touch_jql

# Wert des Auswahlfelds fuer "als neue Person uebernehmen".
NEW_PERSON = "__neu__"

# Platzhalter im Entfernen-Feld, solange die Merkliste leer ist. Textual lehnt
# ein Auswahlfeld ohne Optionen ab, wenn es keinen Leerwert haben darf.
NO_MEMBER = "__niemand__"

# Liefert Host, Mailadresse, Token und Proxy aus den aktuellen Eingabefeldern.
# Als Rueckruf, damit das Panel den Einstellungs-Bildschirm nicht kennen muss
# und frisch eingetippte Zugangsdaten sofort greifen.
Credentials = Callable[[], tuple[str, str, str, str]]


class TeamRosterPanel(Vertical):
    """Suchen, uebernehmen, entfernen - die Merkliste in einem Widget."""

    def __init__(self, stored: list[dict[str, object]], credentials: Credentials) -> None:
        """Baut das Panel auf.

        Args:
            stored:
                Die gespeicherte Merkliste in ihrer Speicherform.
            credentials:
                Rueckruf fuer die aktuellen Zugangsdaten.
        """
        super().__init__(id="team-panel")
        self._roster: Roster = from_storage(stored)
        self._credentials = credentials
        self._hits: list[AccountCandidate] = []

    def compose(self):  # type: ignore[no-untyped-def] # Textual-Signatur
        """Baut die Oberflaeche des Panels.

        Bewusst knapp: die Seite steckt in einem Dialog, der auf einem
        30-Zeilen-Terminal nur rund ein Dutzend Zeilen fuer den Inhalt uebrig
        laesst. Ein ausfuehrlicher Erklaerkasten hat hier am 10.08.2026 dafuer
        gesorgt, dass Trefferliste, Uebernahme und Merkliste komplett
        unterhalb des Sichtbaren lagen. Die Begruendung, warum ueber den
        Namen gesucht wird, steht in der README - im Dialog steht nur, was
        man zum Bedienen wissen muss.
        """
        yield Static(t("settings.team_intro"), classes="team-intro")

        with Horizontal(classes="team-row"):
            yield Input(placeholder=t("settings.team_search_ph"), id="team-search")
            yield Button(t("settings.team_search"), id="team-btn-search")

        yield DataTable(id="team-hits", cursor_type="row")
        yield Static("", id="team-state", classes="team-state", markup=False)

        with Horizontal(classes="team-row"):
            yield Label(t("settings.team_add_as"))
            # Die erste Option steht schon hier: Textual lehnt ein leeres
            # Auswahlfeld ab, wenn es keinen Leerwert haben darf.
            yield Select(
                [(t("settings.team_new_person"), NEW_PERSON)],
                value=NEW_PERSON,
                id="team-target",
                allow_blank=False,
            )
            yield Input(placeholder=t("settings.team_name_ph"), id="team-name")
            yield Button(t("settings.team_add"), id="team-btn-add", variant="primary")

        with Horizontal(classes="team-row"):
            # Entfernt wird ueber ein Auswahlfeld statt ueber eine zweite
            # Tabelle. Die Tabelle lag auf einem 30-Zeilen-Terminal ausserhalb
            # des Bildes, und von ihr war nur die Ueberschrift zu sehen - eine
            # Beschriftung ohne Inhalt. Das Auswahlfeld fuehrt dieselbe Liste
            # vollstaendig und braucht eine Zeile statt sieben.
            yield Label(t("settings.team_remove_who"))
            yield Select(
                [(t("settings.team_nobody"), NO_MEMBER)],
                value=NO_MEMBER,
                id="team-remove-target",
                allow_blank=False,
            )
            yield Button(t("settings.team_remove"), id="team-btn-remove")

    def on_mount(self) -> None:
        """Setzt die Spaltenkoepfe und zeigt den gespeicherten Stand."""
        hits = self.query_one("#team-hits", DataTable)
        hits.add_columns(
            t("settings.team_col_name"),
            t("settings.team_col_mail"),
            t("settings.team_col_open"),
            t("settings.team_col_last"),
        )
        self._refresh_roster()

    # --- Aussenschnittstelle ------------------------------------------

    def storage(self) -> list[dict[str, object]]:
        """Liefert die Merkliste in ihrer Speicherform."""
        return to_storage(self._roster)

    # --- Suche ---------------------------------------------------------

    @on(Button.Pressed, "#team-btn-search")
    def _on_search_pressed(self) -> None:
        """Startet die Suche ueber den Knopf."""
        self._start_search()

    @on(Input.Submitted, "#team-search")
    def _on_search_submitted(self) -> None:
        """Startet die Suche mit der Eingabetaste."""
        self._start_search()

    def _start_search(self) -> None:
        """Prueft die Eingabe und stoesst die Suche an."""
        query = self.query_one("#team-search", Input).value.strip()
        if not query:
            return
        host, email, token, proxy = self._credentials()
        if not host or not email or not token:
            self.notify(t("settings.team_need_creds"), severity="warning")
            return
        self.notify(t("settings.team_searching"))
        self._search(query, host, email, token, proxy)

    @work(exclusive=True)
    async def _search(self, query: str, host: str, email: str, token: str, proxy: str) -> None:
        """Sucht Konten und reichert sie um Anzahl und juengstes Datum an.

        Args:
            query:
                Der Suchbegriff, ueblicherweise ein Nachname.
            host:
                Basis-URL der Instanz.
            email:
                Anmeldeadresse fuer die Abfrage.
            token:
                API-Token.
            proxy:
                Optionaler Proxy.
        """
        client = JiraClient(
            host=host,
            email=email,
            token=token,
            legacy=False,
            proxy=proxy,
            tls=getattr(self.app, "tls_settings", None),
        )
        try:
            found = parse_search(await client.fetch_people(query))
            facts = await client.fetch_account_facts(
                [c.account_id for c in found],
                lambda aid: assigned_jql([aid]),
                last_touch_jql,
            )
        except JiraClientError as exc:
            self.notify(str(exc), severity="error")
            return
        except Exception as exc:  # noqa: BLE001 - jede Netzwerkpanne als Hinweis
            self.notify(str(exc), severity="error")
            return

        angereichert: list[AccountCandidate] = []
        for kandidat in found:
            zahlen = facts.get(kandidat.account_id)
            if zahlen is None:
                # Abruf gescheitert: Spalten bleiben leer statt geraten.
                angereichert.append(kandidat)
                continue
            offen, juengst = zahlen
            mit_datum = with_last_touch(kandidat, juengst)
            angereichert.append(
                AccountCandidate(
                    account_id=mit_datum.account_id,
                    display_name=mit_datum.display_name,
                    email=mit_datum.email,
                    avatar_url=mit_datum.avatar_url,
                    open_count=offen,
                    last_touch=mit_datum.last_touch,
                )
            )

        self._hits = sort_candidates(angereichert)
        self._refresh_hits()
        if not self._hits:
            self.notify(t("settings.team_no_hits"), severity="warning")
        else:
            self.notify(t("settings.team_hits", count=len(self._hits)))

    # --- Uebernehmen und Entfernen -------------------------------------

    @on(DataTable.RowSelected, "#team-hits")
    def _on_hit_selected(self, event: DataTable.RowSelected) -> None:
        """Enter auf einem Treffer uebernimmt ihn sofort.

        Der Knopf allein reichte nicht: er stand unterhalb des sichtbaren
        Bereichs, und wer einen Treffer markiert und speichert, erwartet
        ohnehin, dass er damit uebernommen ist. Der Knopf bleibt fuer die
        Maus und fuer den Fall, dass eine Zuordnung eingestellt werden soll.
        """
        event.stop()
        self._add_selected()

    @on(Button.Pressed, "#team-btn-add")
    def _on_add_pressed(self) -> None:
        """Uebernimmt das gewaehlte Konto ueber den Knopf."""
        self._add_selected()

    def _add_selected(self) -> None:
        """Uebernimmt das gewaehlte Konto in die Merkliste."""
        kandidat = self._selected_hit()
        if kandidat is None:
            self.notify(t("settings.team_pick_hit"), severity="warning")
            return

        bereits = {kennung for m in self._roster.members for kennung in m.account_ids}
        if kandidat.account_id in bereits:
            self.notify(t("settings.team_duplicate"), severity="warning")
            return

        wunschname = self.query_one("#team-name", Input).value.strip()
        ziel = str(self.query_one("#team-target", Select).value or NEW_PERSON)

        if ziel == NEW_PERSON:
            mitglied = merge_accounts([kandidat], name=wunschname)
            self._roster.members.append(mitglied)
            self.notify(t("settings.team_added", name=mitglied.display_name))
        else:
            vorhanden = self._roster.find(ziel)
            if vorhanden is None:
                self.notify(t("settings.team_pick_member"), severity="warning")
                return
            index = self._roster.members.index(vorhanden)
            erweitert = merge_accounts(
                [
                    *self._known_candidates(vorhanden.account_ids),
                    kandidat,
                ],
                name=wunschname or vorhanden.display_name,
            )
            self._roster.members[index] = erweitert
            self.notify(
                t(
                    "settings.team_extended",
                    name=erweitert.display_name,
                    count=len(erweitert.account_ids),
                )
            )

        self.query_one("#team-name", Input).value = ""
        # Suchbegriff ist verbraucht, der Fokus geht zurueck ins Feld: der
        # naechste Name laesst sich sofort tippen. Die Trefferliste bleibt
        # bewusst stehen - faellt einem hinterher auf, dass ein weiteres Konto
        # zu derselben Person gehoert, ist es noch da.
        suche = self.query_one("#team-search", Input)
        suche.value = ""
        suche.focus()
        self._refresh_roster()

    @on(Button.Pressed, "#team-btn-remove")
    def _on_remove_pressed(self) -> None:
        """Nimmt die im Auswahlfeld genannte Person aus der Merkliste."""
        name = str(self.query_one("#team-remove-target", Select).value)
        gewaehlt = self._roster.find(name) if name != NO_MEMBER else None
        if gewaehlt is None:
            self.notify(t("settings.team_pick_member"), severity="warning")
            return
        self._roster.members.remove(gewaehlt)
        self.notify(t("settings.team_removed", name=gewaehlt.display_name))
        self._refresh_roster()

    # --- Innere Helfer --------------------------------------------------

    def _known_candidates(self, account_ids: tuple[str, ...]) -> list[AccountCandidate]:
        """Baut aus bekannten Kennungen wieder Kandidaten.

        Die Reihenfolge der gespeicherten Kennungen ist bereits die nach
        Aktualitaet sortierte. Sie wird hier ueber absteigende Ersatzdaten
        erhalten, damit ein hinzukommendes Konto sich korrekt einsortiert,
        ohne dass alle alten Datumsangaben neu geholt werden muessen.
        """
        basis = dt.datetime(2000, 1, 1, tzinfo=dt.UTC)
        return [
            AccountCandidate(
                account_id=kennung,
                display_name="",
                last_touch=basis - dt.timedelta(days=rang),
            )
            for rang, kennung in enumerate(account_ids)
        ]

    def _selected_hit(self) -> AccountCandidate | None:
        """Liefert das in der Trefferliste markierte Konto."""
        if not self._hits:
            return None
        zeile = self.query_one("#team-hits", DataTable).cursor_row
        if zeile is None or not (0 <= zeile < len(self._hits)):
            return None
        return self._hits[zeile]

    def _refresh_hits(self) -> None:
        """Zeichnet die Trefferliste neu."""
        tabelle = self.query_one("#team-hits", DataTable)
        tabelle.clear()
        for kandidat in self._hits:
            tabelle.add_row(
                Text(kandidat.display_name),
                Text(kandidat.email or t("settings.team_no_mail")),
                "-" if kandidat.open_count is None else str(kandidat.open_count),
                self._datum(kandidat.last_touch),
            )

    def _refresh_state(self) -> None:
        """Schreibt den Stand der Merkliste direkt unter die Trefferliste.

        Diese Zeile ist die einzige Rueckmeldung, die ohne Blaettern zu sehen
        ist. Ohne sie bleibt nach dem Uebernehmen offen, ob etwas passiert
        ist - die Merkliste selbst steht weiter unten.
        """
        namen = [m.display_name for m in self._roster.members]
        text = (
            # Getrennt mit senkrechtem Strich, nicht mit Komma: die Namen
            # selbst enthalten eines ("Nachname, Vorname"), und zwei Eintraege
            # lesen sich sonst wie vier.
            t("settings.team_state", count=len(namen), names=" | ".join(namen))
            if namen
            else t("settings.team_state_empty")
        )
        self.query_one("#team-state", Static).update(text)

    def _refresh_roster(self) -> None:
        """Sortiert die Merkliste und fuellt die beiden Auswahlfelder."""
        self._roster.members.sort(key=lambda m: m.display_name.casefold())
        namen = [(m.display_name, m.display_name) for m in self._roster.members]

        ziel = self.query_one("#team-target", Select)
        ziel.set_options([(t("settings.team_new_person"), NEW_PERSON), *namen])
        ziel.value = NEW_PERSON

        entfernen = self.query_one("#team-remove-target", Select)
        entfernen.set_options(namen or [(t("settings.team_nobody"), NO_MEMBER)])
        entfernen.value = namen[0][1] if namen else NO_MEMBER

        self._refresh_state()

    @staticmethod
    def _datum(stamp: dt.datetime | None) -> str:
        """Formatiert einen Zeitpunkt deutsch, leer wird zu "nie"."""
        return stamp.strftime("%d.%m.%Y") if stamp else t("settings.team_never")
