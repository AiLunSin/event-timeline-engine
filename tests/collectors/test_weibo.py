"""Tests for the experimental Weibo hot search collector."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from chronicle.config import Settings
from collectors.errors import RobotsDeniedError
from collectors.weibo import WeiboHotCollector

FIXTURES = Path(__file__).parent / "fixtures"
WEIBO_PAYLOAD = json.loads((FIXTURES / "weibo_hot.json").read_text(encoding="utf-8"))
ALLOW_ROBOTS = "User-agent: *\nAllow: /\n"
DISALLOW_ROBOTS = "User-agent: *\nDisallow: /ajax\n"


def make_settings(**overrides) -> Settings:
    values = {
        "weibo_hot_enabled": True,
        "weibo_hot_url": "https://weibo.example.com/ajax/side/hotSearch",
        "weibo_hot_limit": 30,
        "weibo_hot_timeout": 5,
        "weibo_hot_max_retries": 0,
        "weibo_hot_min_interval": 300,
        "hot_user_agent": "EventTimelineEngine/test",
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def make_client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_disabled_by_default() -> None:
    collector = WeiboHotCollector(Settings(_env_file=None))
    assert collector.enabled is False
    assert collector.fetch() == []


def test_parses_fixture_when_allowed() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text=ALLOW_ROBOTS)
        return httpx.Response(200, json=WEIBO_PAYLOAD)

    collector = WeiboHotCollector(make_settings(), client=make_client(handler))
    documents = collector.fetch()

    assert len(documents) == 2
    assert documents[0].title == "微博示例一"
    assert documents[0].source == "weibo_hot"
    assert documents[0].external_id is not None
    assert documents[0].external_id.startswith("weibo-")
    assert documents[0].content == "微博示例一说明"


def test_robots_denied_blocks_before_api_request() -> None:
    api_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal api_calls
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text=DISALLOW_ROBOTS)
        api_calls += 1
        return httpx.Response(200, json=WEIBO_PAYLOAD)

    collector = WeiboHotCollector(make_settings(), client=make_client(handler))

    with pytest.raises(RobotsDeniedError):
        collector.fetch()
    assert api_calls == 0
