"""Public Telegram channel scraper backed by ``https://t.me/s/<channel>``."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests
from bs4 import BeautifulSoup, FeatureNotFound, Tag

from ..common import (
    BaseParser,
    ParsedEvent,
    RetryConfig,
    parse_int,
    parse_optional_int,
    retry_with_backoff,
)
from ..common.text import clean_text, extract_price


def _attr_str(tag: Tag, attr: str) -> str | None:
    """Return a single string attribute value from a BeautifulSoup tag."""
    value = tag.get(attr)
    if isinstance(value, str):
        return value
    if isinstance(value, list) and value and isinstance(value[0], str):
        return value[0]
    return None


_DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/130.0.0.0 Safari/537.36"
)


@dataclass(slots=True)
class TelegramScraperConfig:
    """Configuration for ``TelegramChannelParser``."""

    channels_file: Path
    user_agent: str = _DEFAULT_USER_AGENT
    max_channels: int | None = None
    max_messages_per_channel: int = 20


class TelegramChannelParser(BaseParser):
    """Scrape public Telegram channels via their web preview pages."""

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        super().__init__(config)
        channels_file = self.config.get("channels_file") or "configs/telegram/channels.json"
        self.scraper_cfg = TelegramScraperConfig(
            channels_file=Path(str(channels_file)),
            user_agent=str(
                self.config.get("user_agent")
                or self.config.get("browser_user_agent")
                or _DEFAULT_USER_AGENT
            ),
            max_channels=parse_optional_int(self.config.get("max_channels")),
            max_messages_per_channel=parse_int(
                self.config.get("max_messages_per_channel"), default=20
            ),
        )
        self.session: requests.Session | None = None

    async def initialize(self) -> None:
        """Create a reusable ``requests.Session`` with the configured User-Agent."""
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": self.scraper_cfg.user_agent})

    async def cleanup(self) -> None:
        """Close the active HTTP session if present."""
        if self.session is not None:
            loop = asyncio.get_running_loop()
            await loop.run_in_executor(None, self.session.close)
            self.session = None

    def _load_channels(self) -> list[dict[str, str]]:
        """Load channel definitions from ``scraper_cfg.channels_file``."""
        if not self.scraper_cfg.channels_file.exists():
            return []
        try:
            data = json.loads(self.scraper_cfg.channels_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        if not isinstance(data, list):
            return []

        channels: list[dict[str, str]] = []
        for item in data:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "").strip("@").strip()
            if not name:
                continue
            title = str(item.get("title") or name)
            url = str(item.get("url") or f"https://t.me/{name}")
            channels.append({"name": name, "title": title, "url": url})
        return channels

    @retry_with_backoff(config=RetryConfig(max_attempts=3, base_delay=1.0))
    async def get_categories(self) -> list[dict[str, str]]:
        """Return configured Telegram channels as parser categories."""
        channels = self._load_channels()
        if self.scraper_cfg.max_channels is not None:
            channels = channels[: self.scraper_cfg.max_channels]
        return channels

    def _fetch_channel_html_sync(self, channel: str) -> str:
        """Fetch raw HTML for ``https://t.me/s/<channel>``."""
        if self.session is None:
            self.session = requests.Session()
            self.session.headers.update({"User-Agent": self.scraper_cfg.user_agent})
        url = f"https://t.me/s/{channel}"
        resp = self.session.get(url, timeout=30)
        if resp.status_code != 200:
            raise RuntimeError(f"Failed to fetch channel page {url}: {resp.status_code}")
        return resp.text

    def _parse_channel_messages(self, html: str, channel: str) -> list[dict[str, str | None]]:
        """Extract normalized message dictionaries from Telegram web preview HTML."""
        try:
            soup = BeautifulSoup(html, "lxml")
        except FeatureNotFound:
            soup = BeautifulSoup(html, "html.parser")

        items: list[dict[str, str | None]] = []
        for msg in soup.select("div.tgme_widget_message_wrap"):
            try:
                root = msg.select_one("div.tgme_widget_message")
                if not isinstance(root, Tag):
                    continue
                data_post = _attr_str(root, "data-post")
                if not data_post or "/" not in data_post:
                    continue
                handle, msg_id = data_post.split("/", 1)
                url = f"https://t.me/{handle}/{msg_id}"
                text_node = root.select_one(".tgme_widget_message_text")
                text = clean_text(text_node.get_text("\n")) if text_node else None
                if not text:
                    continue
                title = text.split("\n", 1)[0]
                if len(title.strip()) < 3:
                    title = text[:80]
                time_tag = root.select_one("time")
                date_str = _attr_str(time_tag, "datetime") if isinstance(time_tag, Tag) else None
                img = root.select_one(
                    "a.tgme_widget_message_photo_wrap img, .tgme_widget_message_photo img"
                )
                image = _attr_str(img, "src") if isinstance(img, Tag) else None
                price = extract_price(text)
                items.append(
                    {
                        "title": title.strip()[:500],
                        "url": url,
                        "category": channel,
                        "description": text[:2000],
                        "date": date_str,
                        "price": price,
                        "venue": None,
                        "image": image,
                    }
                )
            except Exception:
                continue
        return items

    @retry_with_backoff(config=RetryConfig(max_attempts=3, base_delay=1.0))
    async def scrape_category(self, category: dict[str, str]) -> AsyncIterator[ParsedEvent]:
        """Yield ``ParsedEvent`` objects extracted from a single Telegram channel."""
        channel = category["name"]
        loop = asyncio.get_running_loop()
        html = await loop.run_in_executor(None, self._fetch_channel_html_sync, channel)
        messages = await loop.run_in_executor(None, self._parse_channel_messages, html, channel)
        if not messages:
            return

        count = 0
        for item in messages:
            title = item["title"]
            url = item["url"]
            if not title or not url:
                continue
            yield ParsedEvent(
                title=title,
                url=url,
                category=channel,
                description=item.get("description"),
                date=item.get("date"),
                price=item.get("price"),
                venue=item.get("venue"),
                image=item.get("image"),
            )
            count += 1
            if (
                self.scraper_cfg.max_messages_per_channel
                and count >= self.scraper_cfg.max_messages_per_channel
            ):
                break

    async def scrape_event_details(self, event_url: str) -> dict[str, Any] | None:
        """Telegram web previews do not expose separate event detail pages."""
        return None
