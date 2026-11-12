"""robots.txt policy with a small per-origin cache."""

from __future__ import annotations

from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx


class RobotsPolicy:
    """Check robots.txt for a specific origin before a collector request."""

    def __init__(
        self,
        client: httpx.Client,
        user_agent: str,
        *,
        timeout: float = 10,
    ) -> None:
        self._client = client
        self._user_agent = user_agent
        self._timeout = timeout
        self._cache: dict[str, RobotFileParser | bool | None] = {}
        self.last_error: str | None = None

    def allowed(self, url: str) -> bool:
        self.last_error = None
        robots_url = _robots_url(url)
        if robots_url not in self._cache:
            self._cache[robots_url] = self._load(robots_url)
        decision = self._cache[robots_url]
        if decision is None:
            return True
        if decision is False:
            return False
        if decision is True:
            return True
        return decision.can_fetch(self._user_agent, url)

    def _load(self, robots_url: str) -> RobotFileParser | bool | None:
        try:
            response = self._client.get(robots_url, timeout=self._timeout)
            if response.status_code == 404:
                return None
            if response.status_code in {401, 403}:
                return False
            if response.status_code >= 500:
                self.last_error = f"robots.txt returned {response.status_code}"
                return None
            response.raise_for_status()
        except Exception as exc:
            self.last_error = f"{type(exc).__name__}: {exc}"
            return None

        parser = RobotFileParser()
        parser.parse(response.text.splitlines())
        return parser


def _robots_url(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}/robots.txt"
