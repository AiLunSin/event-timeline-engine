"""Tests for the RSS collector using mocked HTTP responses."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from chronicle.config import Settings
from collectors.errors import CollectorError
from collectors.rss import RSSCollector

FIXTURES = Path(__file__).parent / "fixtures"
RSS2 = (FIXTURES / "rss_rss2.xml").read_bytes()
ATOM = (FIXTURES / "rss_atom.xml").read_bytes()
ARTICLE_HTML = b"""
<html>
  <body>
    <article>
      <h1>Acme X1</h1>
      <p>Full article text about the X1 sensor, battery life, and availability.</p>
    </article>
  </body>
</html>
"""


def make_settings(**overrides) -> Settings:
    values = {
        "rss_enabled": True,
        "rss_feeds": ["https://rss.example.com/feed"],
        "rss_timeout": 5,
        "rss_max_retries": 0,
        "rss_fetch_fulltext": False,
        "rss_fulltext_min_chars": 500,
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def make_client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_parses_rss_and_atom_feeds() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "rss.example.com":
            return httpx.Response(200, content=RSS2)
        return httpx.Response(200, content=ATOM)

    settings = make_settings(
        rss_feeds=["https://rss.example.com/feed", "https://atom.example.org/feed"]
    )
    collector = RSSCollector(settings, client=make_client(handler))

    documents = collector.fetch()

    assert len(documents) == 4
    assert {document.source for document in documents} == {
        "rss:rss.example.com",
        "rss:atom.example.org",
    }
    first = next(
        document
        for document in documents
        if document.title == "Acme launches X1 device"
    )
    assert first.url == "https://example.com/x1?utm_source=rss"
    assert first.external_id == "example-x1"
    assert first.published_at is not None
    assert "battery powered sensor" in first.content


def test_single_feed_failure_does_not_block_others() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "bad.example.com":
            return httpx.Response(500)
        return httpx.Response(200, content=RSS2)

    settings = make_settings(
        rss_feeds=["https://bad.example.com/feed", "https://good.example.com/feed"]
    )
    collector = RSSCollector(settings, client=make_client(handler))

    documents = collector.fetch()

    assert len(documents) == 2
    assert len(collector.last_warnings) == 1
    assert "bad.example.com" in collector.last_warnings[0]


def test_all_feeds_fail_raises_collector_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503)

    collector = RSSCollector(make_settings(), client=make_client(handler))

    with pytest.raises(CollectorError, match="all RSS feeds failed"):
        collector.fetch()
    assert collector.last_warnings


def test_429_is_retried(monkeypatch) -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(429, headers={"Retry-After": "0"})
        return httpx.Response(200, content=RSS2)

    monkeypatch.setattr("collectors.rss.time.sleep", lambda _seconds: None)
    settings = make_settings(rss_max_retries=1)
    collector = RSSCollector(settings, client=make_client(handler))

    documents = collector.fetch()

    assert len(documents) == 2
    assert calls == 2


def test_4xx_is_not_retried() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(404)

    settings = make_settings(rss_max_retries=3)
    collector = RSSCollector(settings, client=make_client(handler))

    with pytest.raises(CollectorError):
        collector.fetch()
    assert calls == 1


def test_timeout_is_retried_and_isolated(monkeypatch) -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if request.url.host == "slow.example.com":
            raise httpx.ReadTimeout("slow", request=request)
        return httpx.Response(200, content=RSS2)

    monkeypatch.setattr("collectors.rss.time.sleep", lambda _seconds: None)
    settings = make_settings(
        rss_feeds=["https://slow.example.com/feed", "https://good.example.com/feed"],
        rss_max_retries=1,
    )
    collector = RSSCollector(settings, client=make_client(handler))

    documents = collector.fetch()

    assert len(documents) == 2
    assert len(collector.last_warnings) == 1
    assert calls == 3


def test_fulltext_disabled_does_not_request_articles() -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(200, content=RSS2)

    settings = make_settings(rss_fetch_fulltext=False)
    collector = RSSCollector(settings, client=make_client(handler))

    documents = collector.fetch()

    assert len(documents) == 2
    assert calls == ["https://rss.example.com/feed"]
    assert "battery powered sensor" in documents[0].content


def test_fulltext_enabled_fetches_article_html() -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        if request.url.path.endswith("/feed"):
            return httpx.Response(200, content=RSS2)
        return httpx.Response(200, content=ARTICLE_HTML)

    settings = make_settings(rss_fetch_fulltext=True, rss_fulltext_min_chars=500)
    collector = RSSCollector(settings, client=make_client(handler))

    documents = collector.fetch()

    assert len(documents) == 2
    assert len(calls) == 3
    assert any("Full article text" in document.content for document in documents)


def test_disabled_collector_returns_empty() -> None:
    collector = RSSCollector(make_settings(rss_enabled=False))
    assert collector.enabled is False
    assert collector.health_check() is False
    assert collector.fetch() == []


def test_health_check_false_without_feeds() -> None:
    collector = RSSCollector(make_settings(rss_feeds=[]))
    assert collector.enabled is False
    assert collector.health_check() is False
