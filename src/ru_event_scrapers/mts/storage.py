"""SQLite storage backend for deduplicated MTS Live events."""

from __future__ import annotations

import json
import logging
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from .models import Event

logger = logging.getLogger(__name__)


class EventStorage:
    """Persistent SQLite store with URL/date/venue-based deduplication."""

    def __init__(self, db_path: str | Path = "mts_live_events.db") -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_database()

    def _init_database(self) -> None:
        """Create the events table and lookup indexes if they do not exist."""
        with self._get_connection() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS events (
                    event_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    url TEXT NOT NULL,
                    region TEXT,
                    category TEXT,
                    event_date TEXT,
                    place TEXT,
                    price TEXT,
                    fetched_at TEXT NOT NULL,
                    data_json TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_events_region
                ON events(region)
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_events_category
                ON events(category)
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_events_date
                ON events(event_date)
                """
            )
            conn.commit()
            logger.info("Initialized SQLite database at %s", self.db_path)

    @contextmanager
    def _get_connection(self) -> Iterator[sqlite3.Connection]:
        """Yield a SQLite connection and always close it on exit."""
        conn = sqlite3.connect(self.db_path)
        try:
            yield conn
        finally:
            conn.close()

    def is_event_exists(self, event_id: str) -> bool:
        """Return ``True`` if an event with ``event_id`` is already stored."""
        with self._get_connection() as conn:
            cursor = conn.execute(
                "SELECT 1 FROM events WHERE event_id = ? LIMIT 1",
                (event_id,),
            )
            return cursor.fetchone() is not None

    def add_event(self, event: Event) -> bool:
        """Insert a single event, returning ``True`` only if it was newly added."""
        with self._get_connection() as conn:
            cursor = conn.execute(
                """
                INSERT OR IGNORE INTO events (
                    event_id,
                    name,
                    url,
                    region,
                    category,
                    event_date,
                    place,
                    price,
                    fetched_at,
                    data_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event.event_id,
                    event.name,
                    event.url,
                    event.region,
                    event.category,
                    event.date,
                    event.place,
                    event.price,
                    event.fetched_at,
                    json.dumps(event.to_dict(), ensure_ascii=False),
                ),
            )
            conn.commit()
            return cursor.rowcount > 0

    def add_events_batch(self, events: list[Event]) -> int:
        """Insert a batch of events in a single transaction, returning inserted count."""
        if not events:
            return 0
        with self._get_connection() as conn:
            before = conn.total_changes
            for event in events:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO events (
                        event_id,
                        name,
                        url,
                        region,
                        category,
                        event_date,
                        place,
                        price,
                        fetched_at,
                        data_json
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        event.event_id,
                        event.name,
                        event.url,
                        event.region,
                        event.category,
                        event.date,
                        event.place,
                        event.price,
                        event.fetched_at,
                        json.dumps(event.to_dict(), ensure_ascii=False),
                    ),
                )
            conn.commit()
            return conn.total_changes - before

    def get_existing_event_ids(self, region: str | None = None) -> set[str]:
        """Return all stored ``event_id`` values, optionally filtered by region."""
        with self._get_connection() as conn:
            if region:
                cursor = conn.execute(
                    "SELECT event_id FROM events WHERE region = ?",
                    (region,),
                )
            else:
                cursor = conn.execute("SELECT event_id FROM events")
            return {str(row[0]) for row in cursor.fetchall()}

    def get_event_count(self, region: str | None = None) -> int:
        """Return the number of stored events, optionally filtered by region."""
        with self._get_connection() as conn:
            if region:
                cursor = conn.execute(
                    "SELECT COUNT(*) FROM events WHERE region = ?",
                    (region,),
                )
            else:
                cursor = conn.execute("SELECT COUNT(*) FROM events")
            row = cursor.fetchone()
            return int(row[0]) if row is not None else 0

    def clear_old_events(self, days: int = 30) -> int:
        """Delete events created more than ``days`` days ago and return deleted count."""
        with self._get_connection() as conn:
            cursor = conn.execute(
                """
                DELETE FROM events
                WHERE created_at < datetime('now', '-' || ? || ' days')
                """,
                (days,),
            )
            deleted = cursor.rowcount
            conn.commit()
            logger.info("Deleted %s old events (older than %s days)", deleted, days)
            return max(0, int(deleted))
