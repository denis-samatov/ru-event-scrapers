"""Base interfaces and data types for parsers."""

from __future__ import annotations

import abc
from dataclasses import dataclass
from typing import AsyncIterator, Dict, List, Optional


@dataclass
class ParsedEvent:
    """A lightweight event container returned by parsers.

    Fields mirror the common attributes used across parsers.
    """

    title: str
    url: str
    category: str
    description: Optional[str] = None
    date: Optional[str] = None
    price: Optional[str] = None
    venue: Optional[str] = None
    image: Optional[str] = None
    # Extended (optional) fields
    full_title: Optional[str] = None
    full_description: Optional[str] = None
    prices: Optional[List[str]] = None
    dates: Optional[List[str]] = None
    has_schedule: Optional[bool] = None


class BaseParser(abc.ABC):
    """Abstract base class for all parsers."""

    def __init__(self, config: Optional[Dict] = None):
        """
        Initializes a new parser instance.

        Args:
            config: A dictionary containing configuration options for the parser.
        """
        self.config = config or {}

    @abc.abstractmethod
    async def initialize(self) -> None:
        """Initialize resources (e.g., session, browser)."""

    @abc.abstractmethod
    async def cleanup(self) -> None:
        """Free resources (e.g., close session, browser)."""

    @abc.abstractmethod
    async def get_categories(self) -> List[Dict]:
        """Return a list of dicts describing categories/channels to scrape."""

    @abc.abstractmethod
    async def scrape_category(self, category: Dict) -> AsyncIterator[ParsedEvent]:
        """Yield ParsedEvent objects discovered within the given category."""

    @abc.abstractmethod
    async def scrape_event_details(self, event_url: str) -> Optional[Dict]:
        """Optional: fetch detailed information for a single event."""

    async def test_connection(self) -> bool:
        """Basic smoke test: initialize, list categories, cleanup.

        Returns:
            True if the connection was successful, False otherwise.
        """
        try:
            await self.initialize()
            items = await self.get_categories()
            await self.cleanup()
            return bool(items)
        except Exception:
            return False

