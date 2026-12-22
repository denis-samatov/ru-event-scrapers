"""Data models for the MTS Live event scraper."""

from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any


def _generate_event_id(url: str, date: str, place: str) -> str:
    """Return a deterministic SHA-1 event identifier from URL, date, and venue."""
    base = f"{url.strip()}|{date.strip()}|{place.strip()}"
    return hashlib.sha1(base.encode("utf-8")).hexdigest()


@dataclass
class Event:
    """Structured event record produced by ``MTSLiveParser``."""

    name: str
    url: str
    date: str
    place: str
    price: str
    image_url: str | None = None
    tags: list[str] | None = None
    description: str | None = None
    category: str | None = None
    region: str | None = None
    fetched_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    event_id: str = field(init=False)

    def __post_init__(self) -> None:
        self.event_id = _generate_event_id(self.url or "", self.date or "", self.place or "")
        if self.tags is None:
            self.tags = []

    def to_dict(self) -> dict[str, Any]:
        """Serialize the event record to a plain dictionary."""
        return asdict(self)
