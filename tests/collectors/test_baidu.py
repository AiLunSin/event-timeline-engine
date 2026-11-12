"""Tests for the Baidu hot search collector."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from chronicle.config import Settings
from collectors.baidu import BaiduHotCollector
from collectors.errors import CollectorError, RobotsDeniedError

FIXTURES = Path(__file__).parent / "fixtures"
BAIDU_PAYLOAD = json.loads((FIXTURES / "baidu_hot.json").read_text(encoding="utf-8"))
ALLOW_ROBOTS = "User-agent: *\nAllow: /\n"
DISALLOW_ROBOTS = "User-agent: *\nDisallow: /api\n"


def make_settings(**overrides) -> Settings:
    values = {
        "baidu_hot_enabled": True,
        "baidu_hot_url": "https://hot.example.com/api/board",
        "baidu_hot_limit": 30,
        "baidu_hot_timeout": 5,
        "baidu_hot_max_retries": 0,
        "baidu_hot_min_interval": 300,
        "hot_user_agent": "EventTimelineEngine/test",
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def make_client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_parses_normal_items() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text=ALLOW_ROBOTS)
        return httpx.Response(200, json=BAIDU_PAYLOAD)

    collector = BaiduHotCollector(make_settings(), client=make_client(handler))
    documents = collector.fetch()

    assert len(documents) == 2
    assert documents[0].title == "示例热搜一"
    assert documents[0].source == "baidu_hot"
    assert documents[0].external_id is not None
    assert documents[0].external_id.startswith("baidu-")
    assert documents[0].raw_meta["rank"] == 1
    assert documents[1].url.startswith("https://www.baidu.com/s?wd=")
    assert documents[0].published_at is None


def test_robots_denied_blocks_before_api_request() -> None:
    api_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal api_calls
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text=DISALLOW_ROBOTS)
        api_calls += 1
        return httpx.Response(200, json=BAIDU_PAYLOAD)

    collector = BaiduHotCollector(make_settings(), client=make_client(handler))

    with pytest.raises(RobotsDeniedError):
        collector.fetch()
    assert api_calls == 0


def test_429_is_retried(monkeypatch) -> None:
    api_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal api_calls
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text=ALLOW_ROBOTS)
        api_calls += 1
        if api_calls == 1:
            return httpx.Response(429, headers={"Retry-After": "0"})
        return httpx.Response(200, json=BAIDU_PAYLOAD)

    monkeypatch.setattr("collectors.http.time.sleep", lambda _seconds: None)
    collector = BaiduHotCollector(
        make_settings(baidu_hot_max_retries=1), client=make_client(handler)
    )

    documents = collector.fetch()

    assert len(documents) == 2
    assert api_calls == 2


def test_invalid_json_raises() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text=ALLOW_ROBOTS)
        return httpx.Response(200, text="not-json")

    collector = BaiduHotCollector(make_settings(), client=make_client(handler))

    with pytest.raises(CollectorError, match="not valid JSON"):
        collector.fetch()


def test_rate_limit_skips_second_request() -> None:
    api_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal api_calls
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text=ALLOW_ROBOTS)
        api_calls += 1
        return httpx.Response(200, json=BAIDU_PAYLOAD)

    collector = BaiduHotCollector(
        make_settings(),
        client=make_client(handler),
        clock=lambda: 1000.0,
    )

    assert len(collector.fetch()) == 2
    assert collector.fetch() == []
    assert api_calls == 1
    assert any("rate limited" in warning for warning in collector.last_warnings)


def test_disabled_collector_returns_empty() -> None:
    collector = BaiduHotCollector(make_settings(baidu_hot_enabled=False))
    assert collector.enabled is False
    assert collector.fetch() == []


def test_limit_is_respected() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text=ALLOW_ROBOTS)
        return httpx.Response(200, json=BAIDU_PAYLOAD)

    collector = BaiduHotCollector(
        make_settings(baidu_hot_limit=1), client=make_client(handler)
    )
    assert len(collector.fetch()) == 1


def test_unavailable_robots_allows_with_warning() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(503)
        return httpx.Response(200, json=BAIDU_PAYLOAD)

    collector = BaiduHotCollector(make_settings(), client=make_client(handler))
    documents = collector.fetch()

    assert len(documents) == 2
    assert any(
        "robots.txt unavailable" in warning for warning in collector.last_warnings
    )
