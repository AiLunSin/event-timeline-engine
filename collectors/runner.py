"""Collector scheduling, isolation, and source-run persistence."""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeoutError
from dataclasses import dataclass, field
from typing import Callable

from chronicle.config import Settings
from chronicle.logging import ErrorCategory, get_logger, log_exception
from chronicle.storage import db
from collectors.base import BaseCollector
from collectors.errors import CollectorError, RobotsDeniedError
from collectors.registry import CollectorRegistry

logger = get_logger(__name__)


@dataclass(frozen=True)
class SourceRunResult:
    source: str
    status: str
    started_at: int
    finished_at: int
    duration_ms: int
    docs_fetched: int
    docs_stored: int
    warnings: list[str] = field(default_factory=list)
    error: str | None = None
    consecutive_failures: int = 0


class CollectorRunner:
    """Run enabled collectors in priority order with per-source isolation."""

    def __init__(
        self,
        settings: Settings,
        registry: CollectorRegistry,
        *,
        collectors: list[BaseCollector] | None = None,
        clock: Callable[[], float] = time.time,
        sleep: Callable[[float], None] = time.sleep,
        conn_factory: Callable = db.connect,
    ) -> None:
        self.settings = settings
        self.collectors = sorted(
            collectors if collectors is not None else registry.build_enabled(settings),
            key=lambda item: (item.priority, item.source_name),
        )
        self._clock = clock
        self._sleep = sleep
        self._conn_factory = conn_factory

    def run_once(self) -> list[SourceRunResult]:
        conn = self._conn_factory()
        try:
            previous_runs = db.get_source_runs(conn)
            now = int(self._clock())
            results: list[SourceRunResult] = []
            for collector in self.collectors:
                previous = previous_runs.get(collector.source_name)
                if not self._is_due(collector, previous, now):
                    continue
                if self._in_cooldown(previous, now):
                    logger.warning(
                        "Skipping %s during failure cooldown", collector.source_name
                    )
                    continue
                results.append(self._run_collector(conn, collector, previous, now))
            return results
        finally:
            conn.close()

    def loop_forever(self) -> None:
        logger.info(
            "Starting collector runner with %s enabled collector(s)",
            len(self.collectors),
        )
        while True:
            try:
                results = self.run_once()
                if results:
                    logger.info(
                        "Collector cycle complete: %s",
                        ", ".join(
                            f"{result.source}={result.status}"
                            for result in results
                        ),
                    )
            except Exception as exc:
                log_exception(
                    logger,
                    ErrorCategory.SYSTEM,
                    "Collector cycle failed",
                    exc,
                )
            self._sleep(self.settings.collector_interval)

    def _run_collector(
        self,
        conn,
        collector: BaseCollector,
        previous: dict | None,
        now: int,
    ) -> SourceRunResult:
        started_at = now
        collector.clear_warnings()
        status = "ok"
        error: str | None = None
        documents = []

        try:
            documents = self._fetch_with_timeout(collector)
        except RobotsDeniedError as exc:
            status = "blocked"
            error = str(exc)[:500]
        except Exception as exc:
            status = "error"
            error = f"{type(exc).__name__}: {exc}"[:500]

        warnings = [warning[:300] for warning in collector.last_warnings]
        stored = 0
        if status == "ok":
            stored = self._store_documents(conn, collector, documents, started_at, warnings)
            if warnings and stored > 0:
                status = "partial"
            elif warnings and stored == 0:
                status = "error"
                error = error or "collector produced warnings without stored documents"

        finished_at = int(self._clock())
        duration_ms = max(0, int((finished_at - started_at) * 1000))
        previous_failures = (
            int(previous.get("consecutive_failures", 0)) if previous else 0
        )
        if status == "error":
            consecutive_failures = previous_failures + 1
        elif status == "blocked":
            consecutive_failures = previous_failures
        else:
            consecutive_failures = 0
        last_success_at = (
            finished_at
            if status in {"ok", "partial"}
            else (previous.get("last_success_at") if previous else None)
        )

        run = {
            "source": collector.source_name,
            "status": status,
            "last_started_at": started_at,
            "last_finished_at": finished_at,
            "last_success_at": last_success_at,
            "docs_fetched": len(documents),
            "docs_stored": stored,
            "duration_ms": duration_ms,
            "warnings": warnings,
            "error": error,
            "consecutive_failures": consecutive_failures,
        }
        db.upsert_source_run(conn, run)
        return SourceRunResult(
            source=collector.source_name,
            status=status,
            started_at=started_at,
            finished_at=finished_at,
            duration_ms=duration_ms,
            docs_fetched=len(documents),
            docs_stored=stored,
            warnings=warnings,
            error=error,
            consecutive_failures=consecutive_failures,
        )

    def _store_documents(
        self,
        conn,
        collector: BaseCollector,
        documents,
        fetched_at: int,
        warnings: list[str],
    ) -> int:
        stored = 0
        seen: set[tuple[str, str]] = set()
        for document in documents:
            try:
                if not document.title.strip():
                    continue
                key = (document.source, document.resolved_external_id())
                if key in seen:
                    continue
                seen.add(key)
                row = document.to_doc_row(fetched_at=fetched_at)
                row["raw_meta"]["collector"] = collector.source_name
                db.insert_doc(conn, row)
                stored += 1
            except Exception as exc:
                warnings.append(
                    f"failed to store {document.title[:80]!r}: "
                    f"{type(exc).__name__}: {exc}"[:300]
                )
        return stored

    def _fetch_with_timeout(self, collector: BaseCollector):
        timeout = self.settings.collector_run_timeout
        if timeout <= 0:
            return collector.fetch()
        executor = ThreadPoolExecutor(max_workers=1)
        future = executor.submit(collector.fetch)
        try:
            return future.result(timeout=timeout)
        except FutureTimeoutError as exc:
            future.cancel()
            raise CollectorError(
                f"{collector.source_name} timed out after {timeout}s"
            ) from exc
        finally:
            executor.shutdown(wait=False, cancel_futures=True)

    @staticmethod
    def _is_due(
        collector: BaseCollector, previous: dict | None, now: int
    ) -> bool:
        if previous is None:
            return True
        last_started = previous.get("last_started_at")
        if last_started is None:
            return True
        return now - int(last_started) >= int(collector.min_interval)

    def _in_cooldown(self, previous: dict | None, now: int) -> bool:
        if previous is None:
            return False
        failures = int(previous.get("consecutive_failures", 0))
        if failures < self.settings.collector_max_consecutive_failures:
            return False
        last_finished = previous.get("last_finished_at")
        if last_finished is None:
            return False
        return (
            now - int(last_finished)
            < self.settings.collector_failure_cooldown
        )
