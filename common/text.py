"""Text processing utilities used by parsers."""

from __future__ import annotations

import html
import re
from typing import List, Optional


def normalize_whitespace(text: str) -> str:
    """
    Collapses multiple whitespace characters and strips leading/trailing whitespace.

    Args:
        text: The text to be normalized.

    Returns:
        The normalized text.
    """
    if not text:
        return text
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"\n\s*\n", "\n", text)
    return text.strip()


def clean_text(text: Optional[str]) -> Optional[str]:
    """
    Performs a full suite of text cleaning operations.

    Args:
        text: The text to be cleaned.

    Returns:
        The cleaned text.
    """
    if not text or not isinstance(text, str):
        return None
    text = html.unescape(text)
    text = normalize_whitespace(text)
    text = re.sub(r"[\x00-\x08\x0B\x0C\x0E-\x1F\x7F-\x9F]", "", text)
    text = re.sub(r"[\u200B-\u200D\uFEFF]", "", text)
    return text.strip() or None


def extract_price(text: str) -> Optional[str]:
    """
    Extracts a price from a string.

    Args:
        text: The text to be searched.

    Returns:
        The extracted price as a string, or None if no price is found.
    """
    if not text:
        return None
    ruble_patterns = [
        r"(\d{1,3}(?:\s?\d{3})*)\s*₽",
        r"(\d{1,3}(?:\s?\d{3})*)\s*руб",
        r"(\d{1,3}(?:\s?\d{3})*)\s*рублей",
        r"от\s+(\d{1,3}(?:\s?\d{3})*)\s*₽",
        r"до\s+(\d{1,3}(?:\s?\d{3})*)\s*₽",
    ]
    for pattern in ruble_patterns:
        m = re.search(pattern, text, re.IGNORECASE)
        if m:
            return f"{m.group(1).replace(' ', '')} ₽"
    free_patterns = [
        r"бесплатно",
        r"свободный\s+вход",
        r"вход\s+свободный",
        r"free",
        r"0\s*₽",
    ]
    for pattern in free_patterns:
        if re.search(pattern, text, re.IGNORECASE):
            return "Бесплатно"
    return None

