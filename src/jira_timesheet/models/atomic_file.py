"""Dateien so schreiben, dass nie eine halbe zurueckbleibt."""

from __future__ import annotations

import os
from pathlib import Path


def write_text_atomic(path: Path, text: str) -> None:
    """Schreibt erst eine Nachbardatei und tauscht sie dann ein.

    Bricht der Vorgang ab (Absturz, voller Datentraeger), bleibt die alte
    Datei unberuehrt.

    Args:
        path: Die Zieldatei.
        text: Der vollstaendige Inhalt.
    """
    temporary = path.with_name(f"{path.name}.tmp")
    with open(temporary, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)
