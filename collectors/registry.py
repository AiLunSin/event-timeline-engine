"""Collector registration and configuration-driven selection."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import TypeAlias

from chronicle.config import Settings
from collectors.base import BaseCollector

CollectorFactory: TypeAlias = Callable[[Settings], BaseCollector]
_NAME_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")


class CollectorRegistry:
    """Small registry that keeps platform classes out of the core package."""

    def __init__(self) -> None:
        self._factories: dict[str, CollectorFactory] = {}

    def register(self, name: str, factory: CollectorFactory) -> None:
        if not _NAME_PATTERN.fullmatch(name):
            raise ValueError(f"invalid collector name: {name!r}")
        if name in self._factories:
            raise ValueError(f"collector already registered: {name}")
        self._factories[name] = factory

    def names(self) -> tuple[str, ...]:
        return tuple(self._factories)

    def build_all(self, settings: Settings) -> list[BaseCollector]:
        collectors = [factory(settings) for factory in self._factories.values()]
        return sorted(collectors, key=lambda item: (item.priority, item.source_name))

    def build_enabled(self, settings: Settings) -> list[BaseCollector]:
        return [
            collector for collector in self.build_all(settings) if collector.enabled
        ]


def build_default_registry() -> CollectorRegistry:
    """Build the built-in registry lazily to avoid import cycles."""
    from collectors.baidu import BaiduHotCollector
    from collectors.rss import RSSCollector
    from collectors.weibo import WeiboHotCollector

    registry = CollectorRegistry()
    registry.register("rss", RSSCollector)
    registry.register("baidu_hot", BaiduHotCollector)
    registry.register("weibo_hot", WeiboHotCollector)
    return registry
