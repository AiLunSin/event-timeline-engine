"""Tests for RawDocument and shared collector helpers."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from collectors.base import (
    RawDocument,
    canonicalize_url,
    derive_external_id,
)


def make_document(**overrides) -> RawDocument:
    values = {
        "title": "Acme launches X1",
        "url": "https://example.com/news/x1?utm_source=feed",
        "content": "Acme announced the X1 device.",
        "source": "rss:example.com",
    }
    values.update(overrides)
    return RawDocument(**values)


def test_minimal_document_derives_external_id() -> None:
    document = make_document()
    assert document.external_id is None
    assert len(document.resolved_external_id()) == 24
    assert document.resolved_external_id() == derive_external_id(
        document.source, document.url
    )


def test_external_id_is_stable_across_tracking_parameters() -> None:
    first = make_document(url="https://example.com/x1?utm_source=a")
    second = make_document(url="https://example.com/x1?utm_source=b#comments")
    assert first.resolved_external_id() == second.resolved_external_id()


def test_explicit_external_id_is_preserved() -> None:
    document = make_document(external_id="feed-entry-42")
    assert document.resolved_external_id() == "feed-entry-42"


@pytest.mark.parametrize(
    "url",
    [
        "ftp://example.com/file",
        "example.com/news",
        "/relative/path",
        "javascript:alert(1)",
    ],
)
def test_url_must_be_absolute_http(url: str) -> None:
    with pytest.raises(ValidationError):
        make_document(url=url)


def test_empty_title_is_rejected() -> None:
    with pytest.raises(ValidationError):
        make_document(title="   ")


def test_naive_published_at_is_treated_as_utc() -> None:
    document = make_document(published_at=datetime(2026, 11, 12, 10, 30))
    assert document.published_at is not None
    assert document.published_at.tzinfo is timezone.utc
    assert document.published_at.hour == 10


def test_aware_published_at_is_converted_to_utc() -> None:
    source = datetime(2026, 11, 12, 18, 30, tzinfo=timezone.utc)
    document = make_document(published_at=source)
    assert document.published_at == source


def test_to_doc_row_falls_back_to_title_for_empty_content() -> None:
    document = make_document(content="")
    row = document.to_doc_row(fetched_at=1_700_000_000)
    assert row["text"] == "Acme launches X1"
    assert row["ts"] == 1_700_000_000
    assert row["raw_meta"]["source"] == document.source
    assert row["raw_meta"]["fetched_at"] == 1_700_000_000


def test_to_doc_row_uses_published_timestamp() -> None:
    published = datetime(2026, 11, 12, 10, 30, tzinfo=timezone.utc)
    document = make_document(published_at=published)
    row = document.to_doc_row(fetched_at=1_700_000_000)
    assert row["ts"] == int(published.timestamp())


def test_raw_meta_must_be_json_serializable() -> None:
    with pytest.raises(ValidationError):
        make_document(raw_meta={"bad": object()})


def test_canonicalize_url_removes_tracking_fragment_and_default_port() -> None:
    assert (
        canonicalize_url("HTTPS://Example.COM:443/a/b/?utm_source=x&b=2&a=1#comments")
        == "https://example.com/a/b?a=1&b=2"
    )
    assert (
        canonicalize_url("http://example.com:80/x?from=news") == "http://example.com/x"
    )
    assert canonicalize_url("https://example.com") == "https://example.com/"


def test_canonicalize_url_keeps_meaningful_query_parameters() -> None:
    assert (
        canonicalize_url("https://example.com/search?q=event&page=2")
        == "https://example.com/search?page=2&q=event"
    )
