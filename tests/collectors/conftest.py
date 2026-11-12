"""Shared fixtures for collector tests."""

from __future__ import annotations

import pytest

from chronicle.config import Settings
from collectors.base import BaseCollector, RawDocument


@pytest.fixture
def test_settings() -> Settings:
    """Settings isolated from a developer's .env file."""
    return Settings(_env_file=None)


class FakeCollector(BaseCollector):
    """Minimal collector used to exercise registry behavior."""

    source_name = "fake"
    priority = 50

    def __init__(
        self,
        settings: Settings,
        *,
        enabled: bool = True,
        documents: list[RawDocument] | None = None,
    ) -> None:
        super().__init__(settings)
        self.enabled = enabled
        self.documents = documents or []

    def fetch(self) -> list[RawDocument]:
        self.clear_warnings()
        return list(self.documents)
