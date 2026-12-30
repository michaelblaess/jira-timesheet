"""Cache-Service fuer Worklog-Daten abgeschlossener Monate."""

from __future__ import annotations

import json
import logging
import shutil
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from ticketprofiler_tui.models.atomic_file import write_text_atomic
from ticketprofiler_tui.models.timesheet import WorklogEntry

logger = logging.getLogger(__name__)

CACHE_DIR = Path.home() / ".ticketprofiler-tui" / "cache"

# Karenzzeit (in Tagen), bevor ein abgeschlossener Monat in den Cache
# eingefroren wird. Ein gerade beendeter Monat bleibt so lange "live", weil
# dort noch haeufig Worklogs nachgetragen werden (z.B. die letzte Woche zu
# Monatsbeginn). Erst danach ist ein Monat stabil genug fuers Cachen.
_CACHE_GRACE_DAYS = 7

# So viele zurueckgesetzte Caches bleiben im Papierkorb liegen. Der Cache haelt
# Buchungen auf Tickets, die Jira inzwischen archiviert hat - die holt kein
# Abruf zurueck, deshalb wird er nie sofort geloescht.
TRASH_KEEP = 5


@dataclass(frozen=True)
class TrashResult:
    """Ergebnis von move_cache_to_trash.

    Attributes:
        count: Anzahl der verschobenen Monatsdateien.
        target: Ordner im Papierkorb, der den alten Cache jetzt enthaelt.
    """

    count: int
    target: Path


def trash_dir() -> Path:
    """Papierkorb fuer zurueckgesetzte Caches, neben dem Cache-Ordner."""
    return CACHE_DIR.parent / "cache-papierkorb"


def move_cache_to_trash(now: datetime | None = None) -> TrashResult | None:
    """Verschiebt den Cache-Ordner in den Papierkorb, statt ihn zu loeschen.

    Aelter als die neuesten TRASH_KEEP Eintraege im Papierkorb wird entfernt.

    Args:
        now: Zeitpunkt fuer den Ordnernamen. Ohne Angabe jetzt.

    Returns:
        Was verschoben wurde, oder None, wenn kein Cache da war.
    """
    if not CACHE_DIR.is_dir():
        return None
    count = len(list(CACHE_DIR.glob("*.json")))
    stamp = (now or datetime.now()).strftime("%Y-%m-%d_%H-%M-%S")
    target = trash_dir() / stamp
    suffix = 1
    while target.exists():
        suffix += 1
        target = trash_dir() / f"{stamp}_{suffix}"
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(CACHE_DIR), str(target))
    logger.info("Cache mit %d Dateien in den Papierkorb verschoben: %s", count, target)

    entries = sorted(p for p in trash_dir().iterdir() if p.is_dir())
    for old in entries[:-TRASH_KEEP]:
        shutil.rmtree(old, ignore_errors=True)
    return TrashResult(count, target)


class CacheService:
    """Cached Worklog-Daten fuer abgeschlossene Monate.

    Nur Monate die seit mehr als der Karenzzeit (_CACHE_GRACE_DAYS) vorbei sind
    werden gecached. Der aktuelle und der gerade beendete Monat werden immer
    frisch abgerufen.
    """

    @staticmethod
    def is_cacheable(year: int, month: int) -> bool:
        """Prueft ob ein Monat gecached werden darf.

        True nur, wenn der Monat seit mindestens _CACHE_GRACE_DAYS Tagen
        komplett vorbei ist - ein gerade abgeschlossener Monat bleibt waehrend
        der Karenzzeit live (nachtraegliche Worklog-Eintraege).
        """
        # Erster Tag des Folgemonats = Zeitpunkt, ab dem der Monat vorbei ist.
        month_over = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
        return (date.today() - month_over).days >= _CACHE_GRACE_DAYS

    @staticmethod
    def has_cache(year: int, month: int, email: str) -> bool:
        """Prueft, ob es fuer diesen Monat einen lesbaren Cache gibt.

        Eine beschaedigte Datei zaehlt nicht: der Monat stuende sonst mit null
        Stunden da, statt neu geholt zu werden.
        """
        return CacheService._read(year, month, email) is not None

    @staticmethod
    def load(year: int, month: int, email: str) -> list[WorklogEntry]:
        """Laedt gecachte Worklog-Eintraege, leer ohne lesbaren Cache."""
        return CacheService._read(year, month, email) or []

    @staticmethod
    def _read(year: int, month: int, email: str) -> list[WorklogEntry] | None:
        """Liest den Cache eines Monats, bei Schaden dessen Sicherung.

        Returns:
            Die Eintraege, oder None, wenn es weder Datei noch brauchbare Sicherung gibt.
        """
        cache_file = CacheService._cache_path(year, month, email)
        if not cache_file.is_file():
            return None
        entries = CacheService._read_file(cache_file)
        return entries if entries is not None else CacheService._read_file(cache_file.with_suffix(".json.bak"))

    @staticmethod
    def _read_file(cache_file: Path) -> list[WorklogEntry] | None:
        """Liest eine einzelne Cache-Datei, None wenn sie fehlt oder beschaedigt ist."""
        if not cache_file.is_file():
            return None

        try:
            raw = cache_file.read_text(encoding="utf-8")
            data = json.loads(raw)
            if not isinstance(data, list):
                raise ValueError("keine Liste")

            entries: list[WorklogEntry] = []
            for item in data:
                entries.append(
                    WorklogEntry(
                        date=date.fromisoformat(item["date"]),
                        ticket=item.get("ticket", ""),
                        summary=item.get("summary", ""),
                        author=item.get("author", ""),
                        budget=item.get("budget", ""),
                        hours=item.get("hours", 0.0),
                        status=item.get("status", ""),
                        issuetype=item.get("issuetype", ""),
                        epic=item.get("epic", ""),
                        components=item.get("components", ""),
                        labels=item.get("labels", ""),
                        priority=item.get("priority", ""),
                        resolution=item.get("resolution", ""),
                        assignee=item.get("assignee", ""),
                        created=item.get("created", ""),
                        updated=item.get("updated", ""),
                        total_logged=item.get("total_logged", ""),
                    )
                )
            return entries

        except Exception as exc:
            logger.warning("Cache %s nicht lesbar: %s", cache_file.name, exc)
            return None

    @staticmethod
    def save(year: int, month: int, email: str, entries: list[WorklogEntry]) -> None:
        """Speichert Worklog-Eintraege im Cache."""
        if not CacheService.is_cacheable(year, month):
            return

        cache_file = CacheService._cache_path(year, month, email)

        try:
            CACHE_DIR.mkdir(parents=True, exist_ok=True)
            data = []
            for e in entries:
                data.append(
                    {
                        "date": e.date.isoformat(),
                        "ticket": e.ticket,
                        "summary": e.summary,
                        "author": e.author,
                        "budget": e.budget,
                        "hours": e.hours,
                        "status": e.status,
                        "issuetype": e.issuetype,
                        "epic": e.epic,
                        "components": e.components,
                        "labels": e.labels,
                        "priority": e.priority,
                        "resolution": e.resolution,
                        "assignee": e.assignee,
                        "created": e.created,
                        "updated": e.updated,
                        "total_logged": e.total_logged,
                    }
                )

            write_text_atomic(cache_file, json.dumps(data, indent=2, ensure_ascii=False))
        except Exception as exc:
            logger.warning("Cache speichern fehlgeschlagen fuer %d-%02d: %s", year, month, exc)

    @staticmethod
    def _cache_path(year: int, month: int, email: str) -> Path:
        """Erzeugt den Dateipfad fuer einen Cache-Eintrag."""
        safe_email = email.replace("@", "_at_").replace(".", "_")
        return CACHE_DIR / f"{year}-{month:02d}_{safe_email}.json"
