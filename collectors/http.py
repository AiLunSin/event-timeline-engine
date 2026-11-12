"""Shared HTTP retry helpers for collectors."""

from __future__ import annotations

import time

import httpx

RETRYABLE_STATUS = {429, 500, 502, 503, 504}


def get_with_retries(
    client: httpx.Client,
    url: str,
    *,
    max_retries: int,
    timeout: float | None = None,
) -> httpx.Response:
    """GET a URL with bounded retries for transient failures."""
    attempts = max_retries + 1
    last_error: Exception | None = None
    for attempt in range(attempts):
        try:
            response = client.get(url, timeout=timeout)
            if response.status_code in RETRYABLE_STATUS and attempt + 1 < attempts:
                _sleep_before_retry(attempt, response)
                continue
            response.raise_for_status()
            return response
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            last_error = exc
            if attempt + 1 >= attempts:
                break
            _sleep_before_retry(attempt, None)
    raise httpx.HTTPError(f"request failed after {attempts} attempt(s): {last_error}")


def _sleep_before_retry(attempt: int, response: httpx.Response | None) -> None:
    retry_after = response.headers.get("Retry-After") if response is not None else None
    if retry_after and retry_after.isdigit():
        delay = min(int(retry_after), 10)
    else:
        delay = min(2**attempt, 8)
    time.sleep(delay)
