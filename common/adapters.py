"""Adapters to convert ParsedEvent into target schemas."""

from __future__ import annotations

import hashlib
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

from .base import ParsedEvent
from .text import clean_text


def _stable_id_from_url(url: str) -> str:
    """
    Generates a stable, unique identifier from a URL.

    Args:
        url: The URL to process.

    Returns:
        A SHA1 hash of the URL, providing a consistent ID.
    """
    return hashlib.sha1(url.encode("utf-8")).hexdigest()


def _parse_price_bounds(price_text: Optional[str]) -> tuple[float, float]:
    """
    Extracts minimum and maximum price from a string.

    Args:
        price_text: The raw string containing price information (e.g., "100-200 RUB").

    Returns:
        A tuple containing the minimum and maximum price as floats.
        Returns (0.0, 0.0) if no price is found.
    """
    if not price_text:
        return (0.0, 0.0)
    # Extract first integer-like run; best-effort
    import re

    nums = re.findall(r"\d{1,6}", price_text.replace(" ", ""))
    if not nums:
        return (0.0, 0.0)
    values = [float(n) for n in nums[:2]]
    if len(values) == 1:
        return (values[0], values[0])
    lo, hi = min(values[0], values[1]), max(values[0], values[1])
    return (lo, hi)


def to_openroom(event: ParsedEvent, *, language: str = "ru") -> Dict:
    """Map ParsedEvent to an OpenRoom-like dict used by the API.

    This is a pragmatic mapping – fields not available in ParsedEvent
    are filled with reasonable defaults.

    Args:
        event: The event object to be converted.
        language: The language of the event.

    Returns:
        A dictionary containing the event data in OpenRoom format.
    """

    eid = _stable_id_from_url(event.url)
    return {
        "id": eid,
        "user_creator_id": "parser",
        "open_room_name": event.title,
        "category_id": event.category,
        "category_name": event.category,
        "place": event.venue or "",
        "date": event.date or datetime.now(timezone.utc).isoformat(),
        "status": 1,
        "capacity": 0,
        "tags": [],
        "image_url": event.image or "",
        "is_creator": False,
        "is_joined": False,
        "language": language,
        # Keep original fields for debugging if needed
        "raw": {k: v for k, v in asdict(event).items() if v is not None},
    }


def to_ml_dataset_item(
    event: ParsedEvent,
    *,
    source: str,
    city: str = "Moscow",
    default_duration_hours: int = 2,
) -> Dict:
    """Map ParsedEvent into the ML service dataset row (events.json schema).

    Required fields are populated with defaults when missing.
    Datetime fields are ISO 8601 strings.

    Args:
        event: The event object to be converted.
        source: The source of the event (e.g., "telegram").
        city: The city where the event is taking place.
        default_duration_hours: The default duration of the event in hours.

    Returns:
        A dictionary containing the event data in ML dataset format.
    """

    eid = _stable_id_from_url(event.url)
    now = datetime.now(timezone.utc)
    start_time = now
    end_time = now + timedelta(hours=max(1, int(default_duration_hours)))
    price_min, price_max = _parse_price_bounds(event.price)

    return {
        "id": eid,
        "name": event.title,
        "description": clean_text(event.description) or "",
        "category": event.category,
        "tags": [],
        "city": city,
        "location": event.venue or "",
        "start_time": start_time.isoformat(),
        "end_time": end_time.isoformat(),
        "price_min": price_min,
        "price_max": price_max,
        "currency": "RUB",
        "status": "active",
        "source": source,
        "updated_at": now.isoformat(),
        "raw": {k: v for k, v in asdict(event).items() if v is not None},
    }

