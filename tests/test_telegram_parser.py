"""Offline tests for TelegramChannelParser."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

from ru_event_scrapers.telegram import TelegramChannelParser

SAMPLE_HTML = """
<html><body>
  <div class="tgme_widget_message_wrap">
    <div class="tgme_widget_message" data-post="moscow_events/101">
      <div class="tgme_widget_message_text">Jazz Night at Loft<br/>Doors open at 19:00. Tickets 1 500 ₽</div>
      <a class="tgme_widget_message_photo_wrap"><img src="https://cdn.example.com/101.jpg" /></a>
      <time datetime="2026-12-25T19:00:00+03:00"></time>
    </div>
  </div>
  <div class="tgme_widget_message_wrap">
    <div class="tgme_widget_message" data-post="moscow_events/102">
      <div class="tgme_widget_message_text">Open Air Cinema<br/>Вход свободный</div>
      <time datetime="2026-12-26T20:00:00+03:00"></time>
    </div>
  </div>
  <div class="tgme_widget_message_wrap">
    <div class="tgme_widget_message" data-post="moscow_events/103">
      <!-- No text node should be skipped -->
    </div>
  </div>
</body></html>
"""


async def test_load_channels_and_max_channels(tmp_path: Path) -> None:
    channels_file = tmp_path / "channels.json"
    channels_file.write_text(
        json.dumps(
            [
                {"name": "@moscow_events", "title": "Moscow Events"},
                {"name": "spb_afisha"},
                {"name": ""},
            ]
        ),
        encoding="utf-8",
    )
    parser = TelegramChannelParser({"channels_file": str(channels_file), "max_channels": "1"})
    categories = await parser.get_categories()

    assert categories == [
        {
            "name": "moscow_events",
            "title": "Moscow Events",
            "url": "https://t.me/moscow_events",
        }
    ]


async def test_load_channels_missing_or_invalid_returns_empty(tmp_path: Path) -> None:
    missing_parser = TelegramChannelParser({"channels_file": str(tmp_path / "missing.json")})
    assert await missing_parser.get_categories() == []

    bad_file = tmp_path / "bad.json"
    bad_file.write_text("{not valid json", encoding="utf-8")
    bad_parser = TelegramChannelParser({"channels_file": str(bad_file)})
    assert await bad_parser.get_categories() == []


def test_parse_channel_messages_extracts_fields() -> None:
    parser = TelegramChannelParser()
    items = parser._parse_channel_messages(SAMPLE_HTML, "moscow_events")

    assert len(items) == 2
    first, second = items
    assert first["title"] == "Jazz Night at Loft"
    assert first["url"] == "https://t.me/moscow_events/101"
    assert first["date"] == "2026-12-25T19:00:00+03:00"
    assert first["image"] == "https://cdn.example.com/101.jpg"
    assert first["price"] == "1500 ₽"
    assert second["title"] == "Open Air Cinema"
    assert second["price"] == "Бесплатно"


async def test_scrape_category_respects_message_limit() -> None:
    parser = TelegramChannelParser({"max_messages_per_channel": "1"})
    with patch.object(parser, "_fetch_channel_html_sync", return_value=SAMPLE_HTML):
        events = [event async for event in parser.scrape_category({"name": "moscow_events"})]

    assert len(events) == 1
    assert events[0].title == "Jazz Night at Loft"
    assert events[0].category == "moscow_events"
    assert await parser.scrape_event_details(events[0].url) is None
