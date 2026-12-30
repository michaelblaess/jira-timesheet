"""Faelle, in denen still Stunden, Zugangsdaten oder Exporte verloren gingen.

Gefunden im Review vom 30.12.2026, jeder Test bildet einen dort nachgestellten
Ablauf ab.
"""

from __future__ import annotations

import asyncio
import json
import re
from datetime import date
from pathlib import Path
from typing import Any

import httpx
import openpyxl
import pytest
import respx

from ticketprofiler_tui.i18n import load_locale
from ticketprofiler_tui.models.settings import Settings
from ticketprofiler_tui.models.timesheet import Timesheet, WorklogEntry
from ticketprofiler_tui.services import cache_service, month_cache, pdf_exporter
from ticketprofiler_tui.services.cache_service import CacheService
from ticketprofiler_tui.services.duration import parse_hours
from ticketprofiler_tui.services.excel_exporter import ExcelExporter
from ticketprofiler_tui.services.jira_client import JiraClient, JiraClientError
from ticketprofiler_tui.services.markdown_exporter import MarkdownExporter
from ticketprofiler_tui.services.pdf_exporter import PdfExporter
from ticketprofiler_tui.services.ticket_board import relevant_jql
from ticketprofiler_tui.services.ticket_report import lifecycle
from ticketprofiler_tui.services.timesheet_service import TimesheetService

HOST = "https://example.atlassian.net"
API = f"{HOST}/rest/api/3"
MAIL = "ich@example.com"
FIRST, LAST = date(2025, 2, 1), date(2025, 2, 28)


@pytest.fixture(autouse=True)
def _isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    load_locale("de")
    monkeypatch.setattr(cache_service, "CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr(Settings, "SETTINGS_DIR", tmp_path)
    monkeypatch.setattr(Settings, "SETTINGS_FILE", tmp_path / "settings.json")


@pytest.fixture
def waits(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Protokolliert die Wartezeiten, statt sie abzusitzen."""
    seen: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        seen.append(seconds)

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)
    return seen


def entry(ticket: str, hours: float = 1.0, summary: str = "Titel", category: str = "") -> WorklogEntry:
    return WorklogEntry(date(2025, 2, 3), ticket, summary, "Ich", "", hours, category=category)


def sheet(*entries: WorklogEntry) -> Timesheet:
    return TimesheetService.build_timesheet(list(entries), "Müller", MAIL, FIRST, LAST)


def raw_worklog(seconds: int = 3600) -> dict[str, Any]:
    return {"author": {"accountId": "me"}, "started": "2025-02-03T08:00:00.000+0100", "timeSpentSeconds": seconds}


def mock_search(*issues: dict[str, Any]) -> None:
    respx.get(f"{API}/myself").respond(json={"accountId": "me"})
    respx.get(f"{API}/search/jql").respond(json={"isLast": True, "issues": list(issues)})


LONG_ISSUE = {"key": "ABC-1", "fields": {"summary": "x", "worklog": {"maxResults": 20, "total": 25, "worklogs": []}}}


# --- Abruf ------------------------------------------------------------------


@respx.mock
async def test_unreadable_worklogs_do_not_shrink_the_month(waits: list[float]) -> None:
    CacheService.save(2025, 2, MAIL, [entry("ABC-1", 30.0)])
    mock_search(LONG_ISSUE)
    respx.get(f"{API}/issue/ABC-1/worklog").respond(429)
    client = JiraClient(HOST, MAIL, "t")

    with pytest.raises(JiraClientError, match="ABC-1"):
        entries = await client.get_worklogs(FIRST, LAST)
        await month_cache.reconcile(entries, FIRST, LAST, MAIL, client.is_issue_visible)

    assert sum(e.hours for e in CacheService.load(2025, 2, MAIL)) == 30.0
    assert len(waits) == 3


@respx.mock
async def test_rate_limit_is_waited_out(waits: list[float]) -> None:
    mock_search(LONG_ISSUE)
    respx.get(f"{API}/issue/ABC-1/worklog").mock(
        side_effect=[
            httpx.Response(429, headers={"Retry-After": "7"}),
            httpx.Response(200, json={"total": 2, "worklogs": [raw_worklog()]}),
            httpx.Response(200, json={"total": 2, "worklogs": [raw_worklog()]}),
        ]
    )
    entries = await JiraClient(HOST, MAIL, "t").get_worklogs(FIRST, LAST)
    assert (sum(e.hours for e in entries), waits) == (2.0, [7.0])


@respx.mock
async def test_missing_account_id_is_an_error() -> None:
    respx.get(f"{API}/myself").respond(json={})
    with pytest.raises(JiraClientError):
        await JiraClient(HOST, MAIL, "t").get_worklogs(FIRST, LAST)


@respx.mock
async def test_data_center_search_reads_all_pages() -> None:
    def page(request: httpx.Request) -> httpx.Response:
        start = int(request.url.params["startAt"])
        keys = range(start, min(start + 200, 250))
        return httpx.Response(200, json={"total": 250, "issues": [{"key": f"A-{i}"} for i in keys]})

    respx.get(f"{HOST}/rest/api/2/search").mock(side_effect=page)
    _, issues = await JiraClient(HOST, "me", "t", legacy=True).fetch_issues(lambda _: ["x"], "key")
    assert len({i["key"] for i in issues}) == 250


@respx.mock
async def test_one_unknown_key_does_not_cost_all_titles() -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        jql = request.url.params["jql"]
        if "UTF-8" in jql:
            return httpx.Response(400, json={"errorMessages": ["unbekannt"]})
        found = [k for k in ("ABC-1", "ABC-2", "XYZ-3") if k in jql]
        return httpx.Response(200, json={"issues": [{"key": k, "fields": {"summary": f"T {k}"}} for k in found]})

    respx.get(f"{API}/search/jql").mock(side_effect=answer)
    titles = await JiraClient(HOST, MAIL, "t").get_ticket_summaries(["ABC-1", "UTF-8", "ABC-2", "XYZ-3"])
    assert sorted(titles) == ["ABC-1", "ABC-2", "XYZ-3"]


def test_unassigned_tickets_belong_to_my_activity() -> None:
    assert "assignee IS EMPTY" in relevant_jql("acc-1")


# --- Ablage -----------------------------------------------------------------


def test_one_broken_field_keeps_the_access_data() -> None:
    Settings.SETTINGS_FILE.write_text(
        json.dumps({"jira_host": HOST, "jira_token": "T", "search_history": None, "hours_per_day": "7.5"}),
        encoding="utf-8",
    )
    Settings.load().save()
    stored = Settings.load()
    assert (stored.jira_host, stored.jira_token, stored.hours_per_day) == (HOST, "T", 7.5)


def test_unreadable_settings_are_set_aside() -> None:
    Settings.SETTINGS_FILE.write_text('{"jira_token": "T"', encoding="utf-8")
    Settings.load().save()
    kept = list(Settings.SETTINGS_DIR.glob("settings-defekt-*.json"))
    assert [f.read_text(encoding="utf-8") for f in kept] == ['{"jira_token": "T"']


def test_broken_month_is_not_shown_as_empty() -> None:
    CacheService.save(2025, 2, MAIL, [entry("ABC-1", 5.0)])
    path = CacheService._cache_path(2025, 2, MAIL)
    path.write_text("[{", encoding="utf-8")
    assert CacheService.has_cache(2025, 2, MAIL) is False

    path.with_suffix(".json.bak").write_text(
        json.dumps([{"date": "2025-02-03", "ticket": "ABC-1", "hours": 5.0}]), encoding="utf-8"
    )
    assert sum(e.hours for e in CacheService.load(2025, 2, MAIL)) == 5.0


@pytest.mark.parametrize("text", ["inf", "infinity", "nan"])
def test_hours_must_be_a_real_number(text: str) -> None:
    assert parse_hours(text) is None


# --- Export -----------------------------------------------------------------


def pages_of(path: str) -> int:
    return len(re.findall(rb"/Type /Page\b", Path(path).read_bytes()))


@pytest.fixture
def written(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Protokolliert, welcher Text wirklich ins PDF geht."""
    texts: list[str] = []
    original = pdf_exporter._TimesheetPdf.normalize_text

    def spy(self: Any, text: str) -> str:
        result = original(self, text)
        texts.append(result)
        return result

    monkeypatch.setattr(pdf_exporter._TimesheetPdf, "normalize_text", spy)
    return texts


def test_pdf_without_unicode_font(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, written: list[str]) -> None:
    monkeypatch.setattr(pdf_exporter, "_FONT_PAIRS", ())
    PdfExporter().export(
        sheet(entry("ABC-1", summary="Größe \u2013 \u201eneu\u201c 你好")),
        [(date(2025, 2, 4), "\u2014 kein Eintrag \u2014")],
        output_path=str(tmp_path / "a.pdf"),
    )
    assert "- kein Eintrag -" in written
    assert 'Größe - "neu" ??' in written


def test_pdf_with_a_very_long_day(tmp_path: Path, written: list[str]) -> None:
    target = PdfExporter().export(
        sheet(*(entry(f"ABC-{i}", 0.2) for i in range(40))), output_path=str(tmp_path / "a.pdf")
    )
    assert pages_of(target) <= 3
    assert {f"ABC-{i}" for i in range(40)} <= set(written)


def test_excel_writes_titles_literally(tmp_path: Path) -> None:
    title = '=HYPERLINK("http://example.org","Klick")'
    target = ExcelExporter().export(
        sheet(entry("ABC-1", summary=title), entry("ABC-2", summary="a\x0bb")), output_path=str(tmp_path / "a.xlsx")
    )
    cells = {c.value: c.data_type for row in openpyxl.load_workbook(target).active for c in row}
    assert cells[title] == "s"
    assert "ab" in cells


def test_standby_does_not_count_against_the_target() -> None:
    text = MarkdownExporter().render(sheet(entry("ABC-1", 8.0), entry("ABC-2", 2.0, category="standby")), [], 8.0)
    assert "**Differenz:** +0.00 h" in text


def test_nobody_is_not_an_owner() -> None:
    issue = {"key": "ABC-1", "fields": {"created": "2025-02-03T08:00:00.000+0100", "assignee": None}}
    assert lifecycle.from_raw(issue, [], []).ownership == []
