"""RSS and Atom collector."""

from __future__ import annotations

import time
from datetime import datetime, timezone
from urllib.parse import urlsplit

import feedparser
import httpx
from bs4 import BeautifulSoup
from readability import Document

from chronicle.config import Settings
from collectors.base import BaseCollector, RawDocument, derive_external_id
from collectors.errors import CollectorError

_RETRYABLE_STATUS = {429, 500, 502, 503, 504}


class RSSCollector(BaseCollector):
    """Fetch multiple RSS/Atom feeds with per-feed failure isolation."""

    source_name = "rss"
    kind = "rss"
    priority = 20
    description = "RSS and Atom feeds"

    def __init__(
        self, settings: Settings, *, client: httpx.Client | None = None
    ) -> None:
        super().__init__(settings)
        self.feeds = [feed.strip() for feed in settings.rss_feeds if feed.strip()]
        self.enabled = settings.rss_enabled and bool(self.feeds)
        self.min_interval = settings.rss_min_interval
        self._client = client

    def health_check(self) -> bool:
        return self.enabled and bool(self.feeds)

    def fetch(self) -> list[RawDocument]:
        self.clear_warnings()
        if not self.enabled:
            return []

        client, owned = self._make_client()
        documents: list[RawDocument] = []
        seen: set[tuple[str, str]] = set()
        successful_feeds = 0
        try:
            for feed_url in self.feeds:
                try:
                    feed_documents = self._fetch_feed(client, feed_url)
                    successful_feeds += 1
                    for document in feed_documents:
                        key = (document.source, document.resolved_external_id())
                        if key in seen:
                            continue
                        seen.add(key)
                        documents.append(document)
                except Exception as exc:
                    self.add_warning(f"{feed_url}: {type(exc).__name__}: {exc}")
        finally:
            if owned:
                client.close()

        if successful_feeds == 0 and self.feeds:
            raise CollectorError("all RSS feeds failed")
        return documents

    def _make_client(self) -> tuple[httpx.Client, bool]:
        if self._client is not None:
            return self._client, False
        client = httpx.Client(
            headers={"User-Agent": self.settings.rss_user_agent},
            timeout=self.settings.rss_timeout,
            follow_redirects=True,
        )
        return client, True

    def _fetch_feed(self, client: httpx.Client, feed_url: str) -> list[RawDocument]:
        response = self._get_with_retries(client, feed_url)
        parsed = feedparser.parse(response.content)
        entries = parsed.entries[: self.settings.rss_max_items_per_feed]
        if parsed.bozo and not entries:
            raise CollectorError(
                f"invalid feed: {parsed.get('bozo_exception', 'unknown')}"
            )

        feed_title = str(parsed.feed.get("title") or "").strip()
        host = urlsplit(feed_url).netloc.lower() or "unknown"
        source = f"rss:{host}"
        documents: list[RawDocument] = []

        for entry in entries:
            try:
                document = self._parse_entry(
                    client,
                    entry,
                    feed_url=feed_url,
                    feed_title=feed_title,
                    source=source,
                )
            except Exception as exc:
                self.add_warning(
                    f"{feed_url}: skipped entry {entry.get('link', '')}: "
                    f"{type(exc).__name__}: {exc}"
                )
                continue
            if document is not None:
                documents.append(document)
        return documents

    def _parse_entry(
        self,
        client: httpx.Client,
        entry: dict,
        *,
        feed_url: str,
        feed_title: str,
        source: str,
    ) -> RawDocument | None:
        title = _plain_text(str(entry.get("title") or ""))
        link = str(entry.get("link") or "").strip()
        if not title or not link:
            return None

        content = _entry_content(entry)
        if (
            self.settings.rss_fetch_fulltext
            and len(content) < self.settings.rss_fulltext_min_chars
        ):
            fulltext = self._fetch_article_text(client, link)
            if fulltext:
                content = fulltext

        external_id = str(entry.get("id") or entry.get("guid") or "").strip()
        raw_meta = {
            "feed_url": feed_url,
            "feed_title": feed_title,
            "entry_id": external_id or None,
            "published_raw": entry.get("published") or entry.get("updated"),
        }
        return RawDocument(
            title=title,
            url=link,
            content=content[: self.settings.rss_max_content_chars],
            published_at=_entry_datetime(entry),
            source=source,
            external_id=external_id or derive_external_id(source, link),
            raw_meta=raw_meta,
        )

    def _get_with_retries(self, client: httpx.Client, url: str) -> httpx.Response:
        attempts = self.settings.rss_max_retries + 1
        last_error: Exception | None = None
        for attempt in range(attempts):
            try:
                response = client.get(url)
                if response.status_code in _RETRYABLE_STATUS and attempt + 1 < attempts:
                    _sleep_before_retry(attempt, response)
                    continue
                response.raise_for_status()
                return response
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_error = exc
                if attempt + 1 >= attempts:
                    break
                _sleep_before_retry(attempt, None)
        raise CollectorError(
            f"request failed after {attempts} attempt(s): {last_error}"
        )

    def _fetch_article_text(self, client: httpx.Client, url: str) -> str:
        try:
            response = client.get(url, timeout=self.settings.rss_fulltext_timeout)
            response.raise_for_status()
        except Exception as exc:
            self.add_warning(f"fulltext failed for {url}: {type(exc).__name__}: {exc}")
            return ""
        try:
            summary = Document(response.text).summary()
            return _plain_text(summary)[: self.settings.rss_max_content_chars]
        except Exception as exc:
            self.add_warning(
                f"readability failed for {url}: {type(exc).__name__}: {exc}"
            )
            return _plain_text(response.text)[: self.settings.rss_max_content_chars]


def _sleep_before_retry(attempt: int, response: httpx.Response | None) -> None:
    retry_after = response.headers.get("Retry-After") if response is not None else None
    if retry_after and retry_after.isdigit():
        delay = min(int(retry_after), 10)
    else:
        delay = min(2**attempt, 8)
    time.sleep(delay)


def _plain_text(value: str) -> str:
    if not value:
        return ""
    return str(BeautifulSoup(value, "lxml").get_text(" ", strip=True))


def _entry_content(entry: dict) -> str:
    content = entry.get("content")
    if isinstance(content, list) and content:
        value = content[0].get("value") if isinstance(content[0], dict) else None
        if value:
            return _plain_text(str(value))
    summary = entry.get("summary")
    if summary:
        return _plain_text(str(summary))
    return ""


def _entry_datetime(entry: dict) -> datetime | None:
    parsed = entry.get("published_parsed") or entry.get("updated_parsed")
    if not parsed:
        return None
    try:
        return datetime(
            parsed[0],
            parsed[1],
            parsed[2],
            parsed[3],
            parsed[4],
            parsed[5],
            tzinfo=timezone.utc,
        )
    except (TypeError, ValueError):
        return None
