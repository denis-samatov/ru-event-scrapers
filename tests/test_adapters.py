"""Offline tests for downstream event schema adapters."""

from __future__ import annotations

from ru_event_scrapers.common.adapters import (
    _parse_price_bounds,
    _stable_id_from_url,
    to_ml_dataset_item,
    to_openroom,
)
from ru_event_scrapers.common.base import ParsedEvent


def _sample_event() -> ParsedEvent:
    return ParsedEvent(
        title="Indie Night",
        url="https://example.com/events/indie-night",
        category="concert",
        description="Live  bands &amp; DJ sets",
        date="2026-12-30T19:00:00Z",
        price="1 500 - 3 000 ₽",
        venue="Club X",
        image="https://example.com/img.jpg",
    )


def test_stable_id_is_deterministic() -> None:
    url = "https://example.com/event/1"
    assert _stable_id_from_url(url) == _stable_id_from_url(url)
    assert len(_stable_id_from_url(url)) == 40


def test_parse_price_bounds() -> None:
    assert _parse_price_bounds(None) == (0.0, 0.0)
    assert _parse_price_bounds("Бесплатно") == (0.0, 0.0)
    assert _parse_price_bounds("от 1 200 ₽") == (1200.0, 1200.0)
    assert _parse_price_bounds("3000 - 1500 ₽") == (1500.0, 3000.0)
    assert _parse_price_bounds("от 2\xa0500 ₽") == (2500.0, 2500.0)


def test_to_openroom_maps_fields_and_filters_none() -> None:
    event = _sample_event()
    result = to_openroom(event, language="en")

    assert result["id"] == _stable_id_from_url(event.url)
    assert result["open_room_name"] == "Indie Night"
    assert result["place"] == "Club X"
    assert result["language"] == "en"
    assert result["image_url"] == "https://example.com/img.jpg"
    assert "full_title" not in result["raw"]
    assert result["raw"]["title"] == "Indie Night"


def test_to_ml_dataset_item_cleans_description_and_bounds_prices() -> None:
    event = _sample_event()
    result = to_ml_dataset_item(event, source="telegram", city="Kazan", default_duration_hours=3)

    assert result["id"] == _stable_id_from_url(event.url)
    assert result["name"] == "Indie Night"
    assert result["description"] == "Live bands & DJ sets"
    assert result["city"] == "Kazan"
    assert result["source"] == "telegram"
    assert result["price_min"] == 1500.0
    assert result["price_max"] == 3000.0
    assert result["currency"] == "RUB"
    assert "full_description" not in result["raw"]
