"""Pluggable collectors for EventTimelineEngine."""

from collectors.base import (
    BaseCollector,
    RawDocument,
    canonicalize_url,
    derive_external_id,
)
from collectors.errors import CollectorError, RobotsDeniedError
from collectors.registry import CollectorRegistry, build_default_registry
from collectors.runner import CollectorRunner, SourceRunResult

__all__ = [
    "BaseCollector",
    "CollectorError",
    "CollectorRegistry",
    "CollectorRunner",
    "RawDocument",
    "RobotsDeniedError",
    "SourceRunResult",
    "build_default_registry",
    "canonicalize_url",
    "derive_external_id",
]
