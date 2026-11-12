"""Tests for collector registration and ordering."""

from __future__ import annotations

import pytest

from chronicle.config import Settings
from collectors.base import BaseCollector
from collectors.registry import CollectorRegistry, build_default_registry


class RegisteredCollector(BaseCollector):
    source_name = "registered"
    priority = 50

    def __init__(self, settings: Settings, *, enabled: bool = True) -> None:
        super().__init__(settings)
        self.enabled = enabled

    def fetch(self):
        return []


class HotCollector(RegisteredCollector):
    source_name = "hot"
    priority = 10


class RSSCollector(RegisteredCollector):
    source_name = "rss"
    priority = 20


def test_registry_sorts_all_collectors_by_priority(test_settings: Settings) -> None:
    registry = CollectorRegistry()
    registry.register("rss", RSSCollector)
    registry.register("hot", HotCollector)

    collectors = registry.build_all(test_settings)

    assert [collector.source_name for collector in collectors] == ["hot", "rss"]


def test_registry_build_enabled_filters_disabled(test_settings: Settings) -> None:
    registry = CollectorRegistry()
    registry.register(
        "enabled",
        lambda settings: RegisteredCollector(settings, enabled=True),
    )
    registry.register(
        "disabled",
        lambda settings: RegisteredCollector(settings, enabled=False),
    )

    collectors = registry.build_enabled(test_settings)

    assert len(collectors) == 1
    assert collectors[0].enabled is True


def test_registry_rejects_duplicate_names() -> None:
    registry = CollectorRegistry()
    registry.register("fake", RegisteredCollector)
    with pytest.raises(ValueError, match="already registered"):
        registry.register("fake", RegisteredCollector)


@pytest.mark.parametrize("name", ["", "Bad-Name", "9lives", "space name"])
def test_registry_rejects_invalid_names(name: str) -> None:
    registry = CollectorRegistry()
    with pytest.raises(ValueError, match="invalid collector name"):
        registry.register(name, RegisteredCollector)


def test_registry_names_preserves_registration_order() -> None:
    registry = CollectorRegistry()
    registry.register("rss", RSSCollector)
    registry.register("hot", HotCollector)
    assert registry.names() == ("rss", "hot")


def test_health_check_reflects_enabled_state(test_settings: Settings) -> None:
    enabled = RegisteredCollector(test_settings, enabled=True)
    disabled = RegisteredCollector(test_settings, enabled=False)
    assert enabled.health_check() is True
    assert disabled.health_check() is False


def test_add_warning_truncates_long_messages(test_settings: Settings) -> None:
    collector = RegisteredCollector(test_settings)
    collector.clear_warnings()
    collector.add_warning("x" * 1000)
    assert len(collector.last_warnings) == 1
    assert len(collector.last_warnings[0]) == 300


def test_default_registry_registers_builtins(test_settings: Settings) -> None:
    registry = build_default_registry()
    assert registry.names() == ("rss", "baidu_hot", "weibo_hot")

    collectors = registry.build_all(test_settings)
    assert [collector.source_name for collector in collectors] == [
        "baidu_hot",
        "weibo_hot",
        "rss",
    ]

    by_name = {collector.source_name: collector for collector in collectors}
    assert by_name["baidu_hot"].enabled is True
    assert by_name["weibo_hot"].enabled is False
    assert by_name["rss"].enabled is False

