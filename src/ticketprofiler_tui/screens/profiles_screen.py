"""Dialog zum Wechseln, Anlegen und Entfernen von Jira-Zugaengen."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from rich.text import Text
from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Input, OptionList, Static
from textual.widgets.option_list import Option

from ticketprofiler_tui.i18n import t


class ProfileAction(StrEnum):
    """Was mit dem gewaehlten Zugang geschehen soll."""

    SWITCH = "switch"
    ADD = "add"
    RENAME = "rename"
    REMOVE = "remove"


@dataclass(frozen=True)
class ProfileChoice:
    """Ergebnis des Dialogs.

    Attributes:
        action: Die gewuenschte Aktion.
        profile_id: Kennung des gewaehlten Zugangs, leer beim ersten.
        name: Eingegebener Name, nur beim Anlegen und Umbenennen.
    """

    action: ProfileAction
    profile_id: str = ""
    name: str = ""


class ProfilesScreen(ModalScreen[ProfileChoice | None]):
    """Liste der Zugaenge mit Namensfeld. Gibt None bei Abbruch zurueck."""

    DEFAULT_CSS = """
    ProfilesScreen {
        align: center middle;
    }

    ProfilesScreen > Vertical {
        width: 76;
        max-width: 95%;
        height: auto;
        max-height: 95%;
        background: $surface;
        border: thick $accent;
        padding: 0 2;
    }

    ProfilesScreen #profiles-title {
        text-align: center;
        text-style: bold;
        color: $accent;
    }

    ProfilesScreen OptionList {
        height: auto;
        max-height: 8;
    }

    ProfilesScreen #profiles-error {
        color: $error;
        height: auto;
    }

    ProfilesScreen .profiles-buttons {
        height: 3;
        align: center middle;
    }

    ProfilesScreen Button {
        min-width: 10;
        margin: 0 1;
    }
    """

    BINDINGS = [Binding("escape", "cancel", "Esc")]

    def __init__(self, profiles: list[tuple[str, str]], active: str) -> None:
        super().__init__()
        self._profiles = profiles
        self._active = active

    def compose(self) -> ComposeResult:
        """Baut Liste, Namensfeld und Knoepfe."""
        with Vertical():
            yield Static(t("profiles.title"), id="profiles-title")
            yield OptionList(
                *(
                    Option(Text(f"{name}  ({t('profiles.active')})" if key == self._active else name))
                    for key, name in self._profiles
                ),
                id="profiles-list",
            )
            yield Input(placeholder=t("profiles.name_ph"), id="profiles-name")
            yield Static("", id="profiles-error")
            with Horizontal(classes="profiles-buttons"):
                yield Button(t("profiles.switch"), variant="primary", id="profiles-switch")
                yield Button(t("profiles.add"), id="profiles-add")
                yield Button(t("profiles.rename"), id="profiles-rename")
            with Horizontal(classes="profiles-buttons"):
                yield Button(t("profiles.remove"), variant="error", id="profiles-remove")
                yield Button(t("common.btn_cancel_plain"), id="profiles-cancel")

    def on_mount(self) -> None:
        """Markiert den aktiven Zugang."""
        options = self.query_one(OptionList)
        options.highlighted = next((i for i, (key, _) in enumerate(self._profiles) if key == self._active), 0)
        options.focus()

    def _selected(self) -> str:
        return self._profiles[self.query_one(OptionList).highlighted or 0][0]

    def _entered_name(self) -> str:
        return self.query_one("#profiles-name", Input).value.strip()

    def _fail(self, key: str) -> None:
        self.query_one("#profiles-error", Static).update(t(key))

    @on(OptionList.OptionSelected)
    @on(Button.Pressed, "#profiles-switch")
    def _on_switch(self) -> None:
        self.dismiss(ProfileChoice(ProfileAction.SWITCH, self._selected()))

    @on(Input.Submitted)
    @on(Button.Pressed, "#profiles-add")
    def _on_add(self) -> None:
        if not self._entered_name():
            self._fail("profiles.err_name")
            return
        self.dismiss(ProfileChoice(ProfileAction.ADD, name=self._entered_name()))

    @on(Button.Pressed, "#profiles-rename")
    def _on_rename(self) -> None:
        if not self._entered_name():
            self._fail("profiles.err_name")
            return
        self.dismiss(ProfileChoice(ProfileAction.RENAME, self._selected(), self._entered_name()))

    @on(Button.Pressed, "#profiles-remove")
    def _on_remove(self) -> None:
        if self._selected() == self._active:
            self._fail("profiles.err_active")
            return
        self.dismiss(ProfileChoice(ProfileAction.REMOVE, self._selected()))

    @on(Button.Pressed, "#profiles-cancel")
    def action_cancel(self) -> None:
        """Schliesst ohne Aenderung."""
        self.dismiss(None)
