"""Offline tests for text normalization, config parsing, and async retry helpers."""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest

from ru_event_scrapers.common.config import (
    parse_bool,
    parse_float,
    parse_int,
    parse_optional_int,
)
from ru_event_scrapers.common.retry import RetryConfig, retry_with_backoff
from ru_event_scrapers.common.text import clean_text, extract_price, normalize_whitespace


class TestTextUtilities:
    def test_normalize_whitespace_preserves_newlines(self) -> None:
        raw = "  First   line\r\n\r\n   Second\t\tline  \n\nThird  "
        assert normalize_whitespace(raw) == "First line\nSecond line\nThird"

    def test_normalize_whitespace_empty(self) -> None:
        assert normalize_whitespace("") == ""

    def test_clean_text_unescapes_and_strips_invisible_chars(self) -> None:
        raw = "Jazz &amp; Blues\u200b\n\x07  Night   at  8pm "
        assert clean_text(raw) == "Jazz & Blues\nNight at 8pm"

    def test_clean_text_returns_none_for_blank_or_none(self) -> None:
        assert clean_text(None) is None
        assert clean_text("   \n\u200b  ") is None

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("Tickets from 1 500 ₽", "1500 ₽"),
            ("Price: 2000 руб.", "2000 ₽"),
            ("Стоимость 900 рублей", "900 ₽"),
            ("Вход свободный", "Бесплатно"),
            ("Бесплатно по регистрации", "Бесплатно"),
            ("Free entry all evening", "Бесплатно"),
            ("No price mentioned here", None),
            ("", None),
        ],
    )
    def test_extract_price(self, text: str, expected: str | None) -> None:
        assert extract_price(text) == expected


class TestConfigParsing:
    @pytest.mark.parametrize(
        ("value", "default", "expected"),
        [
            (None, True, True),
            (None, False, False),
            (True, False, True),
            (False, True, False),
            (1, False, True),
            (0, True, False),
            ("true", False, True),
            ("YES", False, True),
            ("1", False, True),
            ("on", False, True),
            ("false", True, False),
            ("No", True, False),
            ("0", True, False),
            ("off", True, False),
            ("", True, False),
        ],
    )
    def test_parse_bool_valid(self, value: object, default: bool, expected: bool) -> None:
        assert parse_bool(value, default=default) is expected

    def test_parse_bool_invalid_raises(self) -> None:
        with pytest.raises(ValueError, match="Invalid boolean"):
            parse_bool("maybe")

    def test_parse_int_and_optional_int(self) -> None:
        assert parse_int("15", default=5) == 15
        assert parse_int(None, default=5) == 5
        assert parse_int("  ", default=5) == 5
        assert parse_optional_int("7") == 7
        assert parse_optional_int("") is None
        assert parse_optional_int(None, default=3) == 3

    def test_parse_float(self) -> None:
        assert parse_float("1.25", default=0.5) == 1.25
        assert parse_float(None, default=0.5) == 0.5
        assert parse_float("", default=0.5) == 0.5


class TestRetryWithBackoff:
    async def test_coroutine_retries_then_succeeds(self) -> None:
        attempts = 0

        @retry_with_backoff(
            RetryConfig(
                max_attempts=3,
                base_delay=0.0,
                jitter=False,
                retryable_exceptions=(RuntimeError,),
            )
        )
        async def flaky() -> str:
            nonlocal attempts
            attempts += 1
            if attempts < 3:
                raise RuntimeError("transient")
            return "ok"

        assert await flaky() == "ok"
        assert attempts == 3

    async def test_coroutine_exhausts_retries(self) -> None:
        attempts = 0

        @retry_with_backoff(
            RetryConfig(max_attempts=2, base_delay=0.0, jitter=False)
        )
        async def always_fails() -> None:
            nonlocal attempts
            attempts += 1
            raise ValueError("boom")

        with pytest.raises(ValueError, match="boom"):
            await always_fails()
        assert attempts == 2

    async def test_async_generator_retries_before_first_yield(self) -> None:
        attempts = 0

        @retry_with_backoff(
            RetryConfig(
                max_attempts=3,
                base_delay=0.0,
                jitter=False,
                retryable_exceptions=(ConnectionError,),
            )
        )
        async def stream() -> AsyncIterator[int]:
            nonlocal attempts
            attempts += 1
            if attempts < 2:
                raise ConnectionError("reset before yield")
            yield 1
            yield 2

        items = [item async for item in stream()]
        assert items == [1, 2]
        assert attempts == 2

    async def test_async_generator_does_not_retry_after_first_yield(self) -> None:
        attempts = 0

        @retry_with_backoff(
            RetryConfig(max_attempts=3, base_delay=0.0, jitter=False)
        )
        async def stream() -> AsyncIterator[str]:
            nonlocal attempts
            attempts += 1
            yield "first"
            raise RuntimeError("mid-stream failure")

        collected: list[str] = []
        with pytest.raises(RuntimeError, match="mid-stream failure"):
            async for item in stream():
                collected.append(item)

        assert collected == ["first"]
        assert attempts == 1
