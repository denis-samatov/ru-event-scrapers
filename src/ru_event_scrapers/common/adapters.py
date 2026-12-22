"""Adapters to convert ``ParsedEvent`` records into downstream schemas."""

from __future__ import annotations

import hashlib
import re
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from typing import Any

from .base import ParsedEvent
from .text import clean_text

_PRICE_NUMBER_RE = re.compile(r"\d{1,6}")


def _stable_id_from_url(url: str) -> str:
    """Generate a deterministic SHA-1 identifier from an event URL."""
    return hashlib.sha1(url.encode("utf-8")).hexdigest()


def _parse_price_bounds(price_text: str | None) -> tuple[float, float]:
    """Extract ``(price_min, price_max)`` bounds from a raw price string."""
    if not price_text:
        return (0.0, 0.0)
    normalized = price_text.replace("\xa0", "").replace(" ", "")
    nums = _PRICE_NUMBER_RE.findall(normalized)
    if not nums:
        return (0.0, 0.0)
    values = [float(n) for n in nums[:2]]
    if len(values) == 1:
        return (values[0], values[0])
    return (min(values[0], values[1]), max(values[0], values[1]))


def to_openroom(event: ParsedEvent, *, language: str = "ru") -> dict[str, Any]:
    """Map a ``ParsedEvent`` to an OpenRoom-compatible dictionary."""
    return {
        "id": _stable_id_from_url(event.url),
        "user_creator_id": "parser",
        "open_room_name": event.title,
        "category_id": event.category,
        "category_name": event.category,
        "place": event.venue or "",
        "date": event.date or datetime.now(UTC).isoformat(),
        "status": 1,
        "capacity": 0,
        "tags": [],
        "image_url": event.image or "",
        "is_creator": False,
        "is_joined": False,
        "language": language,
        "raw": {k: v for k, v in asdict(event).items() if v is not None},
    }


def to_ml_dataset_item(
    event: ParsedEvent,
    *,
    source: str,
    city: str = "Moscow",
    default_duration_hours: int = 2,
) -> dict[str, Any]:
    """Map a ``ParsedEvent`` to the ML recommendation dataset schema."""
    now = datetime.now(UTC)
    end_time = now + timedelta(hours=max(1, int(default_duration_hours)))
    price_min, price_max = _parse_price_bounds(event.price)

    return {
        "id": _stable_id_from_url(event.url),
        "name": event.title,
        "description": clean_text(event.description) or "",
        "category": event.category,
        "tags": [],
        "city": city,
        "location": event.venue or "",
        "start_time": now.isoformat(),
        "end_time": end_time.isoformat(),
        "price_min": price_min,
        "price_max": price_max,
        "currency": "RUB",
        "status": "active",
        "source": source,
        "updated_at": now.isoformat(),
        "raw": {k: v for k, v in asdict(event).items() if v is not None},
    }
