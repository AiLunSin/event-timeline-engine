"""Collector-specific exceptions."""

from __future__ import annotations


class CollectorError(RuntimeError):
    """Raised when a collector cannot complete a fetch."""


class RobotsDeniedError(CollectorError):
    """Raised when a site's robots.txt disallows the requested path."""


class CollectorConfigurationError(CollectorError):
    """Raised when a collector is enabled with invalid configuration."""
