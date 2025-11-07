"""Общие модели данных для парсера МТС Live."""
from __future__ import annotations
from dataclasses import dataclass, field, asdict
from datetime import datetime
from typing import Optional, List
import hashlib

def _generate_event_id(url: str, date: str, place: str) -> str:
    """Возвращает стабильный идентификатор события."""
    base = f"{url.strip()}|{date.strip()}|{place.strip()}"
    digest = hashlib.sha1(base.encode("utf-8")).hexdigest()
    return digest

@dataclass
class Event:
    """Унифицированная модель события для парсера МТС Live."""
    name: str
    url: str
    date: str
    place: str
    price: str
    image_url: Optional[str] = None
    tags: Optional[List[str]] = None
    description: Optional[str] = None
    category: Optional[str] = None
    region: Optional[str] = None
    fetched_at: str = field(default_factory=lambda: datetime.utcnow().isoformat())
    event_id: str = field(init=False)
    
    def __post_init__(self) -> None:
        self.event_id = _generate_event_id(self.url or "", self.date or "", self.place or "")
        if self.tags is None:
            self.tags = []
    
    def to_dict(self) -> dict:
        """Возвращает словарь для сериализации."""
        return asdict(self)