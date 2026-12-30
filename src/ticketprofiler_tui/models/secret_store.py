"""Token und Kennwoerter im Schluesselspeicher des Betriebssystems.

Windows-Anmeldeinformationsverwaltung, macOS-Schluesselbund oder der Secret
Service unter Linux. Gibt es keinen, bleibt alles wie bisher in settings.json -
der Zugang darf nie davon abhaengen, dass ein Speicher vorhanden ist.

Die Backends werden je Plattform ausdruecklich importiert statt ueber die
Paket-Metadaten gesucht: im fertigen Programmpaket gibt es diese nicht.
"""

from __future__ import annotations

import logging
import os
import sys
from typing import Protocol

logger = logging.getLogger(__name__)

SERVICE = "ticketprofiler-tui"
# Schaltet den Speicher ab, etwa fuer Tests.
DISABLE_VARIABLE = "TICKETPROFILER_NO_KEYRING"


class SecretBackend(Protocol):
    """Der Teil eines Schluesselspeichers, den die Anwendung braucht."""

    def get_password(self, service: str, username: str) -> str | None:
        """Liest einen Wert, None wenn es ihn nicht gibt."""

    def set_password(self, service: str, username: str, password: str) -> None:
        """Legt einen Wert ab."""

    def delete_password(self, service: str, username: str) -> None:
        """Entfernt einen Wert."""


class SecretStoreError(Exception):
    """Der Schluesselspeicher hat nicht geantwortet oder abgelehnt."""


def system_backend() -> SecretBackend | None:
    """Der Schluesselspeicher dieses Rechners, None wenn keiner nutzbar ist."""
    if os.environ.get(DISABLE_VARIABLE):
        return None
    try:
        backend: SecretBackend
        if sys.platform == "win32":
            from keyring.backends.Windows import WinVaultKeyring

            backend = WinVaultKeyring()  # type: ignore[no-untyped-call]
        elif sys.platform == "darwin":
            from keyring.backends.macOS import Keyring as MacKeyring

            backend = MacKeyring()  # type: ignore[no-untyped-call]
        else:
            from keyring.backends.SecretService import Keyring as SecretServiceKeyring

            # Wirft, wenn kein Dienst laeuft (Server, Container, SSH).
            _ = SecretServiceKeyring.priority
            backend = SecretServiceKeyring()  # type: ignore[no-untyped-call]
    except Exception as exc:  # noqa: BLE001 - ohne Speicher geht es mit der Datei weiter
        logger.info("Kein Schluesselspeicher nutzbar: %s", exc)
        return None
    return backend


class SecretStore:
    """Liest und schreibt Geheimnisse, Fehler immer als ``SecretStoreError``.

    Args:
        backend: Der Speicher, ohne Angabe der des Systems.
    """

    def __init__(self, backend: SecretBackend | None = None) -> None:
        self._backend = backend or system_backend()
        # Letzter bekannter Stand: gespeichert wird bei jeder Kleinigkeit, der
        # Speicher soll nur bei einer echten Aenderung angefasst werden.
        self._known: dict[str, str] = {}

    @property
    def available(self) -> bool:
        """True, wenn es einen Schluesselspeicher gibt."""
        return self._backend is not None

    def read(self, name: str) -> str:
        """Liest einen Wert, leer wenn es ihn nicht gibt."""
        if self._backend is None:
            raise SecretStoreError("kein Schluesselspeicher")
        try:
            value = self._backend.get_password(SERVICE, name) or ""
        except Exception as exc:
            # Nur die Art des Fehlers: sein Text landet im Protokoll und koennte
            # den Wert enthalten.
            raise SecretStoreError(type(exc).__name__) from exc
        self._known[name] = value
        return value

    def write(self, name: str, value: str) -> None:
        """Legt einen Wert ab, ein leerer entfernt ihn."""
        if self._backend is None:
            raise SecretStoreError("kein Schluesselspeicher")
        if self._known.get(name) == value:
            return
        try:
            if value:
                self._backend.set_password(SERVICE, name, value)
                if self._backend.get_password(SERVICE, name) != value:
                    raise SecretStoreError("Wert kam nicht unveraendert zurueck")
            elif self._backend.get_password(SERVICE, name) is not None:
                self._backend.delete_password(SERVICE, name)
        except SecretStoreError:
            raise
        except Exception as exc:
            # Nur die Art des Fehlers: sein Text landet im Protokoll und koennte
            # den Wert enthalten.
            raise SecretStoreError(type(exc).__name__) from exc
        self._known[name] = value
