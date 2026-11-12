"""Collector contracts and shared normalization helpers."""

from __future__ import annotations

import hashlib
import json
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Any, ClassVar, Literal
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator

from chronicle.config import Settings

_TRACKING_KEYS = {
    "fbclid",
    "gclid",
    "igshid",
    "mc_cid",
    "mc_eid",
    "spm",
    "yclid",
}


def _is_tracking_key(key: str) -> bool:
    lowered = key.lower()
    return (
        lowered.startswith("utm_")
        or lowered.startswith("spm_")
        or lowered in _TRACKING_KEYS
        or lowered == "from"
    )


def canonicalize_url(url: str) -> str:
    """Return a stable URL identity without fragments or tracking parameters."""
    parts = urlsplit(url.strip())
    netloc = parts.netloc.lower()
    if parts.scheme.lower() == "http" and netloc.endswith(":80"):
        netloc = netloc[:-3]
    if parts.scheme.lower() == "https" and netloc.endswith(":443"):
        netloc = netloc[:-4]
    query = [
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if not _is_tracking_key(key)
    ]
    path = parts.path.rstrip("/") or "/"
    return urlunsplit(
        (
            parts.scheme.lower(),
            netloc,
            path,
            urlencode(sorted(query)),
            "",
        )
    )


def derive_external_id(source: str, url: str) -> str:
    """Derive a stable source-scoped identifier from a canonical URL."""
    identity = f"{source}\n{canonicalize_url(url)}"
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()[:24]


class RawDocument(BaseModel):
    """Normalized document produced by a collector."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=1000)
    url: str
    content: str = ""
    published_at: datetime | None = None
    source: str = Field(min_length=1, max_length=100)
    raw_meta: dict[str, Any] = Field(default_factory=dict)
    external_id: str | None = Field(default=None, max_length=500)

    @field_validator("url")
    @classmethod
    def validate_url(cls, value: str) -> str:
        parts = urlsplit(value)
        if parts.scheme not in {"http", "https"} or not parts.netloc:
            raise ValueError("url must be an absolute http(s) URL")
        return value

    @field_validator("published_at")
    @classmethod
    def normalize_datetime(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    @field_validator("raw_meta")
    @classmethod
    def validate_raw_meta(cls, value: dict[str, Any]) -> dict[str, Any]:
        try:
            json.dumps(value, ensure_ascii=False)
        except TypeError as exc:
            raise ValueError("raw_meta must be JSON serializable") from exc
        return value

    def resolved_external_id(self) -> str:
        return self.external_id or derive_external_id(self.source, self.url)

    def to_doc_row(self, *, fetched_at: int) -> dict[str, Any]:
        """Map a RawDocument to the storage row used by the core pipeline."""
        published = self.published_at
        ts = int(published.timestamp()) if published else fetched_at
        return {
            "source": self.source,
            "external_id": self.resolved_external_id(),
            "title": self.title,
            "url": self.url,
            "text": self.content or self.title,
            "ts": ts,
            "raw_meta": {
                **self.raw_meta,
                "source": self.source,
                "fetched_at": fetched_at,
            },
        }


class BaseCollector(ABC):
    """Synchronous collector contract.

    Collectors fetch and normalize data only. They must not write to the
    database, cluster documents, or mutate global settings.
    """

    source_name: ClassVar[str]
    kind: ClassVar[Literal["hot", "rss", "other"]] = "other"
    priority: ClassVar[int] = 50
    min_interval: ClassVar[int] = 300
    experimental: ClassVar[bool] = False
    description: ClassVar[str] = ""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.last_warnings: list[str] = []
        self.enabled = True

    @abstractmethod
    def fetch(self) -> list[RawDocument]:
        """Fetch and return normalized documents."""

    def health_check(self) -> bool:
        """Return configuration-level health without performing network I/O."""
        return self.enabled

    def add_warning(self, message: str) -> None:
        self.last_warnings.append(str(message)[:300])

    def clear_warnings(self) -> None:
        self.last_warnings.clear()
