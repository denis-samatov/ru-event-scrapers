"""Offline tests for SeleniumAfishaParser (no browser or selenium required)."""

from __future__ import annotations

import sys
from unittest.mock import MagicMock, patch

import pytest

from ru_event_scrapers.common.exceptions import DependencyError
from ru_event_scrapers.yandex import SeleniumAfishaParser


def test_config_parses_string_booleans_and_ints() -> None:
    parser = SeleniumAfishaParser(
        {
            "headless": "false",
            "parse_selections": "0",
            "parse_event_details": "yes",
            "max_categories": "3",
            "max_events_for_details": "7",
        }
    )
    assert parser.headless is False
    assert parser.parse_selections is False
    assert parser.parse_event_details is True
    assert parser.max_categories == 3
    assert parser.max_events_for_details == 7


async def test_close_popups_async_clicks_button() -> None:
    parser = SeleniumAfishaParser()
    mock_driver = MagicMock()
    mock_button = MagicMock()
    mock_driver.find_element.return_value = mock_button
    parser.driver = mock_driver

    with patch("asyncio.sleep", return_value=None):
        await parser._close_popups_async()

    mock_button.click.assert_called_once()


def test_check_for_captcha() -> None:
    parser = SeleniumAfishaParser()
    mock_driver = MagicMock()
    parser.driver = mock_driver

    mock_driver.page_source = "<html>Please verify: SmartCaptcha</html>"
    assert parser._check_for_captcha() is True

    mock_driver.page_source = "<html>Normal event listing</html>"
    assert parser._check_for_captcha() is False


def test_extract_event_data_valid_and_skipped_selection() -> None:
    parser = SeleniumAfishaParser()

    card = MagicMock()
    card.get_attribute.return_value = "https://afisha.yandex.ru/moscow/concert/event-123"
    card.text = "Symphony Gala"
    child = MagicMock()
    child.text = "1 800 ₽"
    child.get_attribute.return_value = "https://cdn.example.com/poster.jpg"
    card.find_element.return_value = child

    data = parser._extract_event_data(card, "concert")
    assert data is not None
    assert data["title"] == "Symphony Gala"
    assert data["url"] == "https://afisha.yandex.ru/moscow/concert/event-123"
    assert data["category"] == "concert"
    assert data["image"] == "https://cdn.example.com/poster.jpg"

    selection_card = MagicMock()
    selection_card.get_attribute.return_value = "https://afisha.yandex.ru/selections/best"
    selection_card.text = "Best Picks"
    assert parser._extract_event_data(selection_card, "concert") is None


async def test_initialize_raises_dependency_error_when_uc_missing() -> None:
    parser = SeleniumAfishaParser()
    with (
        patch.dict(sys.modules, {"undetected_chromedriver": None}),
        pytest.raises(DependencyError, match="yandex"),
    ):
        await parser.initialize()
