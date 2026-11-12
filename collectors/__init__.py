"""Pluggable collectors for EventTimelineEngine."""

from collectors.base import (
    BaseCollector,
    RawDocument,
    canonicalize_url,
    derive_external_id,
)
from collectors.errors import CollectorError, RobotsDeniedError
from collectors.registry import CollectorRegistry, build_default_registry

__all__ = [
    "BaseCollector",
    "CollectorError",
    "CollectorRegistry",
    "RawDocument",
    "RobotsDeniedError",
    "build_default_registry",
    "canonicalize_url",
    "derive_external_id",
]
