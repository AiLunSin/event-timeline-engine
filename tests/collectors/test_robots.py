"""Tests for robots.txt policy handling."""

from __future__ import annotations

import httpx

from collectors.robots import RobotsPolicy


def make_client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_allowed_by_wildcard_rule() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="User-agent: *\nAllow: /\n")

    policy = RobotsPolicy(make_client(handler), "EventTimelineEngine/0.1")
    assert policy.allowed("https://example.com/news") is True


def test_disallowed_path() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            text="User-agent: *\nDisallow: /private\n",
        )

    policy = RobotsPolicy(make_client(handler), "EventTimelineEngine/0.1")
    assert policy.allowed("https://example.com/private") is False
    assert policy.allowed("https://example.com/public") is True


def test_missing_robots_file_allows() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404)

    policy = RobotsPolicy(make_client(handler), "EventTimelineEngine/0.1")
    assert policy.allowed("https://example.com/news") is True


def test_forbidden_robots_file_denies() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403)

    policy = RobotsPolicy(make_client(handler), "EventTimelineEngine/0.1")
    assert policy.allowed("https://example.com/news") is False


def test_unavailable_robots_file_allows_with_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503)

    policy = RobotsPolicy(make_client(handler), "EventTimelineEngine/0.1")
    assert policy.allowed("https://example.com/news") is True
    assert policy.last_error is not None
    assert "503" in policy.last_error


def test_robots_file_is_cached_per_origin() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, text="User-agent: *\nAllow: /\n")

    policy = RobotsPolicy(make_client(handler), "EventTimelineEngine/0.1")
    assert policy.allowed("https://example.com/one") is True
    assert policy.allowed("https://example.com/two") is True
    assert calls == 1
