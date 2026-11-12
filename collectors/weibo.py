"""Experimental Weibo hot search collector."""

from __future__ import annotations

import hashlib
import time
from datetime import datetime, timezone
from typing import Any, Callable, Iterator
from urllib.parse import quote

import httpx

from chronicle.config import Settings
from collectors.base import BaseCollector, RawDocument
from collectors.errors import CollectorError, RobotsDeniedError
from collectors.http import get_with_retries
from collectors.robots import RobotsPolicy


class WeiboHotCollector(BaseCollector):
    """Collect the public Weibo hot search endpoint when explicitly enabled.

    The default configuration disables this collector. The public endpoint
    currently returns 403, and weibo.com robots.txt disallows generic agents.
    The adapter exists for official or authorized replacement endpoints.
    """

    source_name = "weibo_hot"
    kind = "hot"
    priority = 10
    experimental = True
    description = "Weibo hot search (experimental, disabled by default)"

    def __init__(
        self,
        settings: Settings,
        *,
        client: httpx.Client | None = None,
        clock: Callable[[], float] | None = None,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        super().__init__(settings)
        self.enabled = settings.weibo_hot_enabled
        self.min_interval = settings.weibo_hot_min_interval
        self.url = settings.weibo_hot_url
        self.limit = settings.weibo_hot_limit
        self._client = client
        self._clock = clock or time.monotonic
        self._now = now or (lambda: datetime.now(timezone.utc))
        self._last_fetch_at: float | None = None

    def health_check(self) -> bool:
        return self.enabled

    def fetch(self) -> list[RawDocument]:
        self.clear_warnings()
        if not self.enabled:
            return []
        if not self._allow_request():
            return []

        client, owned = self._make_client()
        try:
            policy = RobotsPolicy(
                client,
                self.settings.hot_user_agent,
                timeout=self.settings.weibo_hot_timeout,
            )
            if not policy.allowed(self.url):
                raise RobotsDeniedError(f"robots.txt disallows {self.url}")
            if policy.last_error:
                self.add_warning(f"robots.txt unavailable: {policy.last_error}")

            try:
                response = get_with_retries(
                    client,
                    self.url,
                    max_retries=self.settings.weibo_hot_max_retries,
                    timeout=self.settings.weibo_hot_timeout,
                )
            except Exception as exc:
                raise CollectorError(f"Weibo hot request failed: {exc}") from exc

            try:
                payload = response.json()
            except ValueError as exc:
                raise CollectorError("Weibo hot response is not valid JSON") from exc

            documents: list[RawDocument] = []
            seen: set[str] = set()
            for rank, item in enumerate(_iter_items(payload), start=1):
                if len(documents) >= self.limit:
                    break
                word = str(item.get("word") or item.get("note") or "").strip()
                if not word or word in seen:
                    continue
                seen.add(word)
                try:
                    documents.append(self._parse_item(item, rank, word))
                except Exception as exc:
                    self.add_warning(
                        f"skipped Weibo item {word!r}: {type(exc).__name__}: {exc}"
                    )
            return documents
        finally:
            if owned:
                client.close()

    def _make_client(self) -> tuple[httpx.Client, bool]:
        if self._client is not None:
            return self._client, False
        client = httpx.Client(
            headers={"User-Agent": self.settings.hot_user_agent},
            timeout=self.settings.weibo_hot_timeout,
            follow_redirects=True,
        )
        return client, True

    def _allow_request(self) -> bool:
        now = self._clock()
        if (
            self._last_fetch_at is not None
            and now - self._last_fetch_at < self.min_interval
        ):
            self.add_warning("rate limited by weibo_hot minimum interval")
            return False
        self._last_fetch_at = now
        return True

    def _parse_item(
        self, item: dict[str, Any], fallback_rank: int, word: str
    ) -> RawDocument:
        rank = _as_rank(item.get("rank") or item.get("index"), fallback_rank)
        note = str(item.get("note") or "").strip()
        url = str(item.get("url") or "").strip()
        if not url:
            url = f"https://s.weibo.com/weibo?q=%23{quote(word)}%23"
        content = note or f"{word}。微博热搜第 {rank} 名"
        date_bucket = self._now().strftime("%Y-%m-%d")
        digest = hashlib.sha256(f"{word}\n{date_bucket}".encode("utf-8")).hexdigest()[
            :20
        ]
        return RawDocument(
            title=word,
            url=url,
            content=content,
            source=self.source_name,
            external_id=f"weibo-{digest}",
            raw_meta={
                "rank": rank,
                "label": item.get("label_name") or item.get("label"),
                "hot_value": item.get("num"),
            },
        )


def _iter_items(value: Any) -> Iterator[dict[str, Any]]:
    if isinstance(value, dict):
        if isinstance(value.get("word"), str) and value["word"].strip():
            yield value
        for child in value.values():
            yield from _iter_items(child)
    elif isinstance(value, list):
        for child in value:
            yield from _iter_items(child)


def _as_rank(value: Any, fallback: int) -> int:
    try:
        rank = int(value)
    except (TypeError, ValueError):
        return fallback
    return rank if rank > 0 else fallback
