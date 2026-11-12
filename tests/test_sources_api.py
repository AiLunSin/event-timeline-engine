"""Tests for health, sources, and timeline metadata."""

from __future__ import annotations

import sqlite3
from unittest.mock import Mock

from fastapi.testclient import TestClient

from apps.api.main import app
from chronicle.storage import db


def make_client(temp_db) -> TestClient:
    return TestClient(app)


def test_health_reports_database_status(temp_db) -> None:
    response = make_client(temp_db).get("/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["status"] == "ok"
    assert payload["database"]["ok"] is True
    assert payload["database"]["schema_version"] == 4


def test_health_degrades_without_database(temp_db, monkeypatch) -> None:
    monkeypatch.setattr(
        db, "connect", Mock(side_effect=sqlite3.OperationalError("down"))
    )

    response = make_client(temp_db).get("/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is False
    assert payload["status"] == "degraded"
    assert payload["database"]["ok"] is False


def test_sources_lists_registered_collectors(temp_db) -> None:
    response = make_client(temp_db).get("/sources")

    assert response.status_code == 200
    payload = response.json()
    collectors = {item["name"]: item for item in payload["collectors"]}
    assert set(collectors) == {"baidu_hot", "weibo_hot", "rss"}
    assert collectors["baidu_hot"]["enabled"] is True
    assert collectors["weibo_hot"]["enabled"] is False
    assert collectors["weibo_hot"]["experimental"] is True
    assert collectors["rss"]["last_run"] is None


def test_sources_includes_latest_run(temp_db) -> None:
    conn = db.connect()
    db.upsert_source_run(
        conn,
        {
            "source": "rss",
            "status": "partial",
            "last_started_at": 100,
            "last_finished_at": 102,
            "last_success_at": 102,
            "docs_fetched": 4,
            "docs_stored": 3,
            "duration_ms": 2000,
            "warnings": ["one feed failed"],
            "error": None,
            "consecutive_failures": 0,
        },
    )
    conn.close()

    payload = make_client(temp_db).get("/sources").json()
    rss = next(item for item in payload["collectors"] if item["name"] == "rss")

    assert rss["last_run"]["status"] == "partial"
    assert rss["last_run"]["docs_fetched"] == 4
    assert rss["last_run"]["warnings"] == ["one feed failed"]


def test_timeline_includes_raw_meta(temp_db) -> None:
    conn = db.connect()
    doc_id = db.insert_doc(
        conn,
        {
            "source": "baidu_hot",
            "external_id": "baidu-1",
            "title": "示例热搜",
            "url": "https://www.baidu.com/s?wd=example",
            "text": "示例热搜。百度热搜第 1 名。",
            "ts": 1000,
            "raw_meta": {"rank": 1, "label": "热"},
        },
    )
    db.upsert_cluster(conn, doc_id, "event-raw", 0.9)
    conn.close()

    payload = make_client(temp_db).get("/events/event-raw/timeline").json()

    assert payload["cluster_id"] == "event-raw"
    assert payload["docs"][0]["raw_meta"]["rank"] == 1
    assert payload["docs"][0]["raw_meta"]["label"] == "热"
