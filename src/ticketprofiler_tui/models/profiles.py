"""Mehrere Jira-Zugaenge nebeneinander.

Der aktive Zugang steht wie immer direkt in den Einstellungen, die uebrigen
liegen als Abbildung in ``Settings.profiles``. Beim Wechsel tauschen sie den
Platz - so muss kein Aufrufer wissen, dass es mehrere gibt.

Der erste Zugang hat eine leere Kennung. Damit behalten Cache und manuelle
Zeiten aus der Zeit davor ihren Platz.
"""

from __future__ import annotations

import copy
from typing import Any
from uuid import uuid4

from ticketprofiler_tui.models.settings import Settings

# Was zu einem Zugang gehoert. Alles andere (Theme, Tasten, Spalten) gilt fuer
# das ganze Programm.
PROFILE_FIELDS: tuple[str, ...] = (
    "jira_host",
    "jira_token",
    "email",
    "use_legacy_api",
    "budget_field",
    "proxy_url",
    "verify_ssl",
    "ca_bundle",
    "client_cert",
    "client_key",
    "client_key_password",
    "hourly_rate",
    "default_customer",
    "ticket_categories",
    "board_active_status",
    "board_backlog_status",
    "board_handback_status",
    "board_acceptance_status",
    "board_closing_status",
    "board_done_status",
    "board_priorities",
    "team_members",
)


def profile_names(settings: Settings) -> list[tuple[str, str]]:
    """Alle Zugaenge als (Kennung, Name), alphabetisch, der aktive eingeschlossen."""
    names = [(settings.profile_id, active_name(settings))]
    names += [(str(entry["profile_id"]), str(entry["profile_name"])) for entry in settings.profiles]
    return sorted(names, key=lambda item: item[1].casefold())


def active_name(settings: Settings) -> str:
    """Name des aktiven Zugangs, ohne eigenen Namen der Rechnername der Instanz."""
    host = settings.jira_host.split("://", 1)[-1].strip("/")
    return settings.profile_name or host or "Jira"


def add_profile(settings: Settings, name: str) -> str:
    """Legt einen leeren Zugang an, ohne zu wechseln.

    Args:
        settings: Die Einstellungen, werden veraendert.
        name: Anzeigename.

    Returns:
        Die Kennung des neuen Zugangs.
    """
    defaults = Settings().to_dict()
    entry: dict[str, Any] = {field: defaults[field] for field in PROFILE_FIELDS}
    # Der Weg nach draussen ist auf einem Rechner meist derselbe.
    for field in ("proxy_url", "verify_ssl", "ca_bundle", "client_cert", "client_key", "client_key_password"):
        entry[field] = getattr(settings, field)
    entry["profile_id"] = uuid4().hex[:8]
    entry["profile_name"] = name.strip()
    settings.profiles.append(entry)
    return str(entry["profile_id"])


def switch_profile(settings: Settings, profile_id: str) -> bool:
    """Macht einen anderen Zugang zum aktiven.

    Args:
        settings: Die Einstellungen, werden veraendert.
        profile_id: Kennung des Ziels.

    Returns:
        False, wenn es die Kennung nicht gibt oder sie schon aktiv ist.
    """
    target = next((entry for entry in settings.profiles if entry["profile_id"] == profile_id), None)
    if target is None or profile_id == settings.profile_id:
        return False
    current: dict[str, Any] = {field: copy.deepcopy(getattr(settings, field)) for field in PROFILE_FIELDS}
    current["profile_id"] = settings.profile_id
    current["profile_name"] = active_name(settings)
    settings.profiles[settings.profiles.index(target)] = current
    for field in (*PROFILE_FIELDS, "profile_id", "profile_name"):
        setattr(settings, field, target[field])
    return True


def rename_profile(settings: Settings, profile_id: str, name: str) -> None:
    """Gibt einem Zugang einen anderen Namen."""
    if profile_id == settings.profile_id:
        settings.profile_name = name.strip()
        return
    for entry in settings.profiles:
        if entry["profile_id"] == profile_id:
            entry["profile_name"] = name.strip()


def remove_profile(settings: Settings, profile_id: str) -> bool:
    """Entfernt einen nicht aktiven Zugang. Cache und manuelle Zeiten bleiben liegen.

    Returns:
        False beim aktiven Zugang oder einer unbekannten Kennung.
    """
    kept = [entry for entry in settings.profiles if entry["profile_id"] != profile_id]
    if len(kept) == len(settings.profiles):
        return False
    settings.profiles = kept
    return True
