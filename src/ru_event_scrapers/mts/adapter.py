"""Async ``BaseParser`` adapter wrapping ``MTSLiveParser``."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Any

from ..common import (
    BaseParser,
    ParsedEvent,
    parse_bool,
    parse_float,
    parse_int,
    parse_optional_int,
)
from .parser import MTSLiveParser
from .settings import MTSSettingsConfig


class MTSParser(BaseParser):
    """Unified async scraper adapter for MTS Live (``https://live.mts.ru``)."""

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        super().__init__(config)
        self.region = str(self.config.get("region") or "moscow")
        self.base_url = str(self.config.get("base_url") or "https://live.mts.ru")
        self.delay = parse_float(self.config.get("delay"), default=1.0)
        self.request_timeout = parse_float(self.config.get("request_timeout"), default=10.0)
        self.retry_total = parse_int(self.config.get("retry_total"), default=3)
        self.max_pages = parse_optional_int(self.config.get("max_pages"))
        self.max_categories = parse_optional_int(self.config.get("max_categories"))
        self.fetch_details = parse_bool(self.config.get("fetch_details"), default=False)
        self.use_tqdm = parse_bool(self.config.get("use_tqdm"), default=False)
        self._parser: MTSLiveParser | None = None

    def _build_parser(self) -> MTSLiveParser:
        settings = MTSSettingsConfig(
            base_url=self.base_url,
            region=self.region,
            delay=self.delay,
            request_timeout=self.request_timeout,
            retry_total=self.retry_total,
            use_tqdm=self.use_tqdm,
        )
        return MTSLiveParser(config=settings)

    def _ensure_parser(self) -> MTSLiveParser:
        if self._parser is None:
            self._parser = self._build_parser()
        return self._parser

    async def initialize(self) -> None:
        """Instantiate the underlying ``MTSLiveParser`` session."""
        self._parser = self._build_parser()

    async def cleanup(self) -> None:
        """Close the underlying HTTP session if initialized."""
        if self._parser is not None:
            loop = asyncio.get_running_loop()
            await loop.run_in_executor(None, self._parser.session.close)
            self._parser = None

    async def get_categories(self) -> list[dict[str, str]]:
        """Discover MTS Live category URLs for the configured region."""
        parser = self._ensure_parser()
        loop = asyncio.get_running_loop()
        urls = await loop.run_in_executor(None, parser.get_category_urls)
        categories = [
            {
                "name": parser._get_category_slug(url),
                "title": parser._get_category_slug(url),
                "url": url,
            }
            for url in urls
        ]
        if self.max_categories is not None:
            categories = categories[: self.max_categories]
        return categories

    async def scrape_category(self, category: dict[str, str]) -> AsyncIterator[ParsedEvent]:
        """Yield ``ParsedEvent`` objects scraped from an MTS Live category."""
        parser = self._ensure_parser()
        loop = asyncio.get_running_loop()
        events = await loop.run_in_executor(
            None,
            lambda: parser.parse_category_events(
                category["url"],
                fetch_details=self.fetch_details,
                max_pages=self.max_pages,
            ),
        )
        for ev in events:
            yield ParsedEvent(
                title=ev.name,
                url=ev.url,
                category=ev.category or category["name"],
                description=ev.description,
                date=ev.date,
                price=ev.price,
                venue=ev.place,
                image=ev.image_url,
            )

    async def scrape_event_details(self, event_url: str) -> dict[str, Any] | None:
        """Fetch optional tags and full description for an MTS Live event URL."""
        parser = self._ensure_parser()
        loop = asyncio.get_running_loop()
        tags, description = await loop.run_in_executor(None, parser.get_event_details, event_url)
        if not tags and not description:
            return None
        details: dict[str, Any] = {}
        if tags:
            details["tags"] = tags
        if description:
            details["full_description"] = description
        return details
