# Prüfen

- **Start:** `.venv\Scripts\python.exe -m <paket>`, bedienen über `app.run_test(size=...)`.
- **Schranken:** `ruff check .`, `mypy src` (dazu mit `--platform linux` und `darwin`, wegen `secret_store.py`), `lint-imports`, `pytest -n 10`.
- **Nie anfassen:** den echten Datenordner im Home. Er enthält das Jira-Token und Buchungen auf
  archivierten Tickets, die kein Abruf zurückholt. In eigenen Skripten `HOME` und `USERPROFILE`
  umbiegen, **bevor** das Paket importiert wird.
- **Nie** gegen eine echte Jira-Instanz prüfen. Attrappen: `FakeClient` in `tests/test_month_flow.py`
  für die Oberfläche, `respx` in `tests/test_jira_client_http.py` für den Client.
- **Falle:** Nach einem Reiterwechsel `_active_tab()` zusichern. Während des Aufbaus springt Textual
  auf den ersten Reiter zurück.
- **Falle:** `load_locale()` vor der App aufrufen, sonst stehen Schlüssel statt Texte da.
- **Größen:** immer auch 80x24 ansehen.
- Schlüsselspeicher: `TICKETPROFILER_NO_KEYRING=1` setzen, er hängt am Benutzer und nicht am umgebogenen Home.
