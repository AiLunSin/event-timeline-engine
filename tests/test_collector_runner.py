"""Tests for the collector runner."""

from __future__ import annotations

import json
import time
from pathlib import Path

import httpx

from chronicle.config import Settings
from chronicle.storage import db
from collectors.baidu import BaiduHotCollector
from collectors.base import BaseCollector, RawDocument
from collectors.errors import RobotsDeniedError
from collectors.registry import CollectorRegistry
from collectors.rss import RSSCollector
from collectors.runner import CollectorRunner


def make_settings(**overrides) -> Settings:
    values = {
        "collector_run_timeout": 5,
        "collector_max_consecutive_failures": 2,
        "collector_failure_cooldown": 60,
        "collector_interval": 1,
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def make_document(
    source: str = "rss:example.com", external_id: str = "1"
) -> RawDocument:
    return RawDocument(
        title=f"Document {external_id}",
        url=f"https://example.com/{external_id}",
        content="Body text",
        source=source,
        external_id=external_id,
    )


class StubCollector(BaseCollector):
    source_name = "stub"

    def __init__(
        self,
        settings: Settings,
        *,
        name: str = "stub",
        priority: int = 50,
        min_interval: int = 0,
        documents: list[RawDocument] | None = None,
        error: Exception | None = None,
        warning: str | None = None,
    ) -> None:
        super().__init__(settings)
        self.source_name = name
        self.priority = priority
        self.min_interval = min_interval
        self.documents = documents or []
        self.error = error
        self.warning = warning
        self.fetch_calls = 0

    def fetch(self) -> list[RawDocument]:
        self.fetch_calls += 1
        self.clear_warnings()
        if self.warning:
            self.add_warning(self.warning)
        if self.error:
            raise self.error
        return list(self.documents)


def test_priority_order_and_isolated_fetch(temp_db, test_settings) -> None:
    low = StubCollector(
        test_settings, name="rss", priority=20, documents=[make_document()]
    )
    high = StubCollector(test_settings, name="hot", priority=10)
    runner = CollectorRunner(
        make_settings(),
        CollectorRegistry(),
        collectors=[low, high],
        clock=lambda: 1000,
    )

    results = runner.run_once()

    assert [result.source for result in results] == ["hot", "rss"]
    assert high.fetch_calls == 1
    assert low.fetch_calls == 1


def test_due_interval_skips_recent_collector(temp_db, test_settings) -> None:
    collector = StubCollector(test_settings, name="rss", min_interval=300)
    now = [1000]
    runner = CollectorRunner(
        make_settings(),
        CollectorRegistry(),
        collectors=[collector],
        clock=lambda: now[0],
    )

    assert len(runner.run_once()) == 1
    now[0] = 1001
    assert runner.run_once() == []
    assert collector.fetch_calls == 1


def test_one_collector_error_does_not_block_another(temp_db, test_settings) -> None:
    bad = StubCollector(
        test_settings, name="bad", priority=10, error=RuntimeError("boom")
    )
    good = StubCollector(
        test_settings,
        name="good",
        priority=20,
        documents=[make_document()],
    )
    runner = CollectorRunner(
        make_settings(),
        CollectorRegistry(),
        collectors=[bad, good],
        clock=lambda: 1000,
    )

    results = runner.run_once()

    by_name = {result.source: result for result in results}
    assert by_name["bad"].status == "error"
    assert by_name["bad"].error is not None
    assert by_name["good"].status == "ok"
    assert by_name["good"].docs_stored == 1

    conn = db.connect()
    runs = db.get_source_runs(conn)
    conn.close()
    assert runs["bad"]["status"] == "error"
    assert runs["good"]["status"] == "ok"


def test_partial_status_and_warning_persistence(temp_db, test_settings) -> None:
    collector = StubCollector(
        test_settings,
        name="rss",
        documents=[make_document()],
        warning="one feed failed",
    )
    runner = CollectorRunner(
        make_settings(),
        CollectorRegistry(),
        collectors=[collector],
        clock=lambda: 1000,
    )

    result = runner.run_once()[0]

    assert result.status == "partial"
    assert result.docs_fetched == 1
    assert result.docs_stored == 1
    conn = db.connect()
    run = db.get_source_run(conn, "rss")
    conn.close()
    assert run["status"] == "partial"
    assert run["warnings"] == ["one feed failed"]


def test_blocked_collector_is_recorded(temp_db, test_settings) -> None:
    collector = StubCollector(
        test_settings,
        name="baidu_hot",
        error=RobotsDeniedError("robots disallow"),
    )
    runner = CollectorRunner(
        make_settings(),
        CollectorRegistry(),
        collectors=[collector],
        clock=lambda: 1000,
    )

    result = runner.run_once()[0]

    assert result.status == "blocked"
    conn = db.connect()
    run = db.get_source_run(conn, "baidu_hot")
    conn.close()
    assert run["status"] == "blocked"


def test_failure_cooldown_skips_after_threshold(temp_db, test_settings) -> None:
    collector = StubCollector(
        test_settings,
        name="rss",
        min_interval=0,
        error=RuntimeError("boom"),
    )
    now = [1000]
    runner = CollectorRunner(
        make_settings(collector_max_consecutive_failures=2),
        CollectorRegistry(),
        collectors=[collector],
        clock=lambda: now[0],
    )

    first = runner.run_once()[0]
    assert first.status == "error"
    assert first.consecutive_failures == 1

    now[0] = 1001
    second = runner.run_once()[0]
    assert second.status == "error"
    assert second.consecutive_failures == 2

    now[0] = 1002
    assert runner.run_once() == []
    assert collector.fetch_calls == 2


def test_duplicate_documents_are_stored_once(temp_db, test_settings) -> None:
    duplicate = make_document()
    collector = StubCollector(
        test_settings,
        name="rss",
        documents=[duplicate, duplicate],
    )
    runner = CollectorRunner(
        make_settings(),
        CollectorRegistry(),
        collectors=[collector],
        clock=lambda: 1000,
    )

    result = runner.run_once()[0]

    assert result.docs_fetched == 2
    assert result.docs_stored == 1
    conn = db.connect()
    assert conn.execute("SELECT COUNT(*) FROM docs").fetchone()[0] == 1
    conn.close()


def test_raw_meta_contains_collector_name(temp_db, test_settings) -> None:
    collector = StubCollector(
        test_settings,
        name="rss",
        documents=[make_document()],
    )
    runner = CollectorRunner(
        make_settings(),
        CollectorRegistry(),
        collectors=[collector],
        clock=lambda: 1000,
    )

    runner.run_once()

    conn = db.connect()
    raw_meta = conn.execute("SELECT raw_meta FROM docs").fetchone()["raw_meta"]
    conn.close()
    assert json.loads(raw_meta)["collector"] == "rss"


def test_runner_timeout_marks_error(temp_db, test_settings) -> None:
    class SlowCollector(StubCollector):
        def fetch(self):
            time.sleep(0.2)
            return []

    collector = SlowCollector(test_settings, name="slow")
    runner = CollectorRunner(
        make_settings(collector_run_timeout=0.05),
        CollectorRegistry(),
        collectors=[collector],
        clock=lambda: 1000,
    )

    result = runner.run_once()[0]

    assert result.status == "error"
    assert "timed out" in (result.error or "")


def test_runner_stores_two_rss_feeds_and_hot_search(temp_db) -> None:
    fixtures = Path(__file__).parent / "collectors" / "fixtures"
    rss2 = (fixtures / "rss_rss2.xml").read_bytes()
    atom = (fixtures / "rss_atom.xml").read_bytes()
    baidu = json.loads((fixtures / "baidu_hot.json").read_text(encoding="utf-8"))
    allow_robots = "User-agent: *\nAllow: /\n"

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "rss.example.com":
            return httpx.Response(200, content=rss2)
        if request.url.host == "atom.example.org":
            return httpx.Response(200, content=atom)
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text=allow_robots)
        if request.url.path == "/api/board":
            return httpx.Response(200, json=baidu)
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    settings = make_settings(
        rss_feeds=["https://rss.example.com/feed", "https://atom.example.org/feed"],
        rss_fetch_fulltext=False,
        rss_max_retries=0,
        baidu_hot_url="https://hot.example.com/api/board",
        baidu_hot_enabled=True,
        baidu_hot_max_retries=0,
    )
    rss = RSSCollector(settings, client=client)
    hot = BaiduHotCollector(settings, client=client)
    runner = CollectorRunner(
        settings,
        CollectorRegistry(),
        collectors=[rss, hot],
        clock=lambda: 1000,
    )

    results = runner.run_once()

    assert [result.source for result in results] == ["baidu_hot", "rss"]
    assert all(result.status == "ok" for result in results)
    assert sum(result.docs_stored for result in results) == 6

    conn = db.connect()
    rows = conn.execute(
        "SELECT source, COUNT(*) AS n FROM docs GROUP BY source ORDER BY source"
    ).fetchall()
    runs = db.get_source_runs(conn)
    conn.close()

    assert {row["source"] for row in rows} == {
        "baidu_hot",
        "rss:atom.example.org",
        "rss:rss.example.com",
    }
    assert sum(row["n"] for row in rows) == 6
    assert runs["rss"]["docs_stored"] == 4
    assert runs["baidu_hot"]["docs_stored"] == 2
