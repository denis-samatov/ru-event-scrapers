"""Configuration parsing helpers for scraper options."""

from __future__ import annotations

from typing import Any

_TRUE_VALUES = frozenset({"true", "1", "yes", "on"})
_FALSE_VALUES = frozenset({"false", "0", "no", "off", ""})


def parse_bool(value: Any, *, default: bool = False) -> bool:
    """Parse a boolean configuration value from bool, int, str, or None.

    Raises:
        ValueError: If ``value`` is a string that is not a recognized boolean token
            or has an unsupported type.
    """
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return bool(value)
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in _TRUE_VALUES:
            return True
        if normalized in _FALSE_VALUES:
            return False
        raise ValueError(f"Invalid boolean value: {value!r}")
    raise ValueError(f"Unsupported boolean value type: {type(value).__name__}")


def parse_int(value: Any, *, default: int) -> int:
    """Parse a required integer configuration value with a default fallback."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return default
    return int(value)


def parse_optional_int(value: Any, *, default: int | None = None) -> int | None:
    """Parse an optional integer configuration value."""
    if value is None:
        return default
    if isinstance(value, str) and not value.strip():
        return default
    return int(value)


def parse_float(value: Any, *, default: float) -> float:
    """Parse a floating-point configuration value with a default fallback."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return default
    return float(value)
