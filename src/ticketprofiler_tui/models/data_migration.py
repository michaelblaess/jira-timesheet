"""Uebernimmt die Daten aus der Zeit, als das Programm jira-timesheet hiess.

Laeuft vor allem anderen: schon das Fehlerprotokoll legt den neuen Ordner an,
und danach saehe es aus, als gaebe es nichts mehr zu uebernehmen.
"""

from __future__ import annotations

import logging
import shutil
from pathlib import Path

logger = logging.getLogger(__name__)

OLD_NAME = ".jira-timesheet"
NEW_NAME = ".ticketprofiler-tui"


def adopt_old_data(home: Path | None = None) -> bool:
    """Kopiert den alten Datenordner einmalig an den neuen Ort.

    Kopiert, nicht verschoben: der Cache haelt Buchungen auf archivierten
    Tickets, die kein Abruf zurueckholt. Der alte Ordner bleibt als Sicherung
    liegen. Erst eine vollstaendige Kopie bekommt den neuen Namen, ein Abbruch
    mittendrin wird beim naechsten Start wiederholt.

    Args:
        home:
            Das Benutzerverzeichnis, ohne Angabe das echte.

    Returns:
        True, wenn Daten uebernommen wurden.
    """
    base = home or Path.home()
    old, new = base / OLD_NAME, base / NEW_NAME
    if new.exists() or not old.is_dir():
        return False
    temporary = base / f"{NEW_NAME}.tmp"
    try:
        if temporary.exists():
            shutil.rmtree(temporary)
        shutil.copytree(old, temporary)
        temporary.rename(new)
    except OSError as exc:
        logger.warning("Daten aus %s nicht uebernommen: %s", old, exc)
        return False
    return True
