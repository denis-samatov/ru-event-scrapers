"""Base interfaces and data models shared by all scrapers."""

from __future__ import annotations

import abc
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any


@dataclass
class ParsedEvent:
    """Normalized event container yielded by all scrapers."""

    title: str
    url: str
    category: str
    description: str | None = None
    date: str | None = None
    price: str | None = None
    venue: str | None = None
    image: str | None = None
    full_title: str | None = None
    full_description: str | None = None
    prices: list[str] | None = None
    dates: list[str] | None = None
    has_schedule: bool | None = None


class BaseParser(abc.ABC):
    """Abstract base class defining the unified async scraper lifecycle."""

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        self.config: dict[str, Any] = dict(config) if config is not None else {}

    @abc.abstractmethod
    async def initialize(self) -> None:
        """Initialize resources (for example, HTTP session or browser driver)."""

    @abc.abstractmethod
    async def cleanup(self) -> None:
        """Release acquired resources."""

    @abc.abstractmethod
    async def get_categories(self) -> list[dict[str, str]]:
        """Return category/channel descriptors to scrape."""

    @abc.abstractmethod
    def scrape_category(self, category: dict[str, str]) -> AsyncIterator[ParsedEvent]:
        """Yield ``ParsedEvent`` objects discovered within the given category."""

    @abc.abstractmethod
    async def scrape_event_details(self, event_url: str) -> dict[str, Any] | None:
        """Fetch optional detailed information for a single event URL."""

    async def test_connection(self) -> bool:
        """Run a basic smoke test: initialize, fetch categories, and clean up."""
        try:
            await self.initialize()
            try:
                items = await self.get_categories()
                return bool(items)
            finally:
                await self.cleanup()
        except Exception:
            return False
