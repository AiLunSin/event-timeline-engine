"""Tests for optional LLM summaries and fallback behavior."""

from __future__ import annotations

import logging

import httpx

from chronicle.config import settings
from chronicle.timeline.summarize import summarize, summarize_event

DOCS = [
    {
        "title": "Acme launches X1",
        "text": "Acme announced the X1 sensor with a new battery.",
    }
]


def extractive() -> str:
    return summarize(DOCS, max_sentences=3)


def enable_llm(monkeypatch, key: str = "sk-test-secret") -> None:
    monkeypatch.setattr(settings, "llm_enabled", True)
    monkeypatch.setattr(settings, "llm_api_key", key)
    monkeypatch.setattr(settings, "llm_base_url", "https://llm.example/v1")
    monkeypatch.setattr(settings, "llm_model", "test-model")
    monkeypatch.setattr(settings, "llm_timeout", 5)


def test_success_returns_llm_text(monkeypatch) -> None:
    enable_llm(monkeypatch)
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "LLM summary."}}]},
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    result = summarize_event(DOCS, client=client)

    assert result == "LLM summary."
    assert len(seen) == 1
    assert seen[0].url.path.endswith("/chat/completions")
    assert seen[0].headers["authorization"] == "Bearer sk-test-secret"


def test_disabled_uses_extractive_without_request(monkeypatch) -> None:
    monkeypatch.setattr(settings, "llm_enabled", False)
    monkeypatch.setattr(settings, "llm_api_key", "sk-test-secret")
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json={})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    assert summarize_event(DOCS, client=client) == extractive()
    assert calls == 0


def test_missing_key_uses_extractive_without_request(monkeypatch) -> None:
    enable_llm(monkeypatch, key="")
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json={})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    assert summarize_event(DOCS, client=client) == extractive()
    assert calls == 0


def test_http_error_falls_back_and_does_not_log_key(monkeypatch, caplog) -> None:
    enable_llm(monkeypatch)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": "unauthorized"})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    with caplog.at_level(logging.WARNING):
        result = summarize_event(DOCS, client=client)

    assert result == extractive()
    assert "sk-test-secret" not in caplog.text


def test_timeout_falls_back(monkeypatch) -> None:
    enable_llm(monkeypatch)

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timeout", request=request)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    assert summarize_event(DOCS, client=client) == extractive()


def test_empty_content_falls_back(monkeypatch) -> None:
    enable_llm(monkeypatch)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "   "}}]},
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    assert summarize_event(DOCS, client=client) == extractive()
