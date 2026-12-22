"""Text processing utilities shared across event scrapers."""

from __future__ import annotations

import html
import re

_HORIZONTAL_WS_RE = re.compile(r"[^\S\n]+")
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0B\x0C\x0E-\x1F\x7F-\x9F]")
_ZERO_WIDTH_RE = re.compile(r"[\u200B-\u200D\uFEFF]")
_RUBLE_PATTERNS = (
    re.compile(r"(\d{1,3}(?:\s?\d{3})*)\s*₽", re.IGNORECASE),
    re.compile(r"(\d{1,3}(?:\s?\d{3})*)\s*рублей", re.IGNORECASE),
    re.compile(r"(\d{1,3}(?:\s?\d{3})*)\s*руб", re.IGNORECASE),  # noqa: RUF001
    re.compile(r"от\s+(\d{1,3}(?:\s?\d{3})*)\s*₽", re.IGNORECASE),
    re.compile(r"до\s+(\d{1,3}(?:\s?\d{3})*)\s*₽", re.IGNORECASE),
)
_FREE_PATTERNS = (
    re.compile(r"бесплатно", re.IGNORECASE),
    re.compile(r"свободный\s+вход", re.IGNORECASE),
    re.compile(r"вход\s+свободный", re.IGNORECASE),
    re.compile(r"\bfree\b", re.IGNORECASE),
    re.compile(r"\b0\s*₽", re.IGNORECASE),
)


def normalize_whitespace(text: str) -> str:
    """Collapse horizontal whitespace per line while preserving line breaks."""
    if not text:
        return text
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    lines: list[str] = []
    for raw_line in normalized.split("\n"):
        collapsed = _HORIZONTAL_WS_RE.sub(" ", raw_line).strip()
        if collapsed:
            lines.append(collapsed)
    return "\n".join(lines)


def clean_text(text: str | None) -> str | None:
    """Unescape HTML entities, strip control/zero-width characters, and normalize whitespace."""
    if not text or not isinstance(text, str):
        return None
    cleaned = html.unescape(text)
    cleaned = _CONTROL_CHARS_RE.sub("", cleaned)
    cleaned = _ZERO_WIDTH_RE.sub("", cleaned)
    cleaned = normalize_whitespace(cleaned)
    return cleaned or None


def extract_price(text: str) -> str | None:
    """Extract a normalized price string (e.g., ``'1500 ₽'`` or ``'Бесплатно'``) from text."""
    if not text:
        return None
    for pattern in _RUBLE_PATTERNS:
        match = pattern.search(text)
        if match:
            return f"{match.group(1).replace(' ', '')} ₽"
    for pattern in _FREE_PATTERNS:
        if pattern.search(text):
            return "Бесплатно"
    return None
