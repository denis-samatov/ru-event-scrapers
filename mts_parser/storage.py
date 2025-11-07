"""Простое хранилище событий для парсера МТС Live."""

import sqlite3
import json
from pathlib import Path
from typing import Set, List, Optional
from contextlib import contextmanager
import logging

from .models import Event

logger = logging.getLogger(__name__)


class EventStorage:
    """SQLite-хранилище для событий МТС Live."""

    def __init__(self, db_path: str = "mts_live_events.db"):
        self.db_path = Path(db_path)
        self._init_database()
    
    def _init_database(self):
        """Инициализация базы данных SQLite."""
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

            # Индексы для быстрого поиска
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
            logger.info(f"База данных инициализирована: {self.db_path}")
    
    @contextmanager
    def _get_connection(self):
        """Context manager для безопасной работы с БД."""
        conn = sqlite3.connect(self.db_path)
        try:
            yield conn
        finally:
            conn.close()
    
    def is_event_exists(self, event_id: str) -> bool:
        """Проверяет, есть ли событие с указанным идентификатором."""
        with self._get_connection() as conn:
            cursor = conn.execute(
                "SELECT 1 FROM events WHERE event_id = ? LIMIT 1",
                (event_id,),
            )
            return cursor.fetchone() is not None
    
    def add_event(self, event: Event) -> bool:
        """
        Добавление события в хранилище.
        Возвращает True если событие новое, False если уже существует.
        """
        with self._get_connection() as conn:
            # PK вместе с INSERT OR IGNORE гарантирует идемпотентность без дополнительного SELECT.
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
            inserted = cursor.rowcount > 0
            if inserted:
                logger.debug(f"Добавлено новое событие: {event.event_id}")
            else:
                logger.debug(f"Пропуск дубликата (PK): {event.event_id}")
            return inserted

    def add_events_batch(self, events: List[Event]) -> int:
        """
        Пакетное добавление событий.
        Возвращает количество добавленных новых событий.
        """
        if not events:
            return 0

        # Используем одну транзакцию для всего батча, чтобы уменьшить накладные расходы.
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
            added_count = conn.total_changes - before
            logger.debug(f"Пакетная вставка завершена: {added_count} новых событий")
            return added_count

    def get_existing_event_ids(self, region: Optional[str] = None) -> Set[str]:
        """Возвращает множество идентификаторов событий (опционально по региону)."""
        with self._get_connection() as conn:
            if region:
                cursor = conn.execute(
                    "SELECT event_id FROM events WHERE region = ?",
                    (region,),
                )
            else:
                cursor = conn.execute("SELECT event_id FROM events")
            
            return {row[0] for row in cursor.fetchall()}

    def get_event_count(self, region: Optional[str] = None) -> int:
        """Возвращает количество сохраненных событий (опционально по региону)."""
        with self._get_connection() as conn:
            if region:
                cursor = conn.execute(
                    "SELECT COUNT(*) FROM events WHERE region = ?",
                    (region,),
                )
            else:
                cursor = conn.execute("SELECT COUNT(*) FROM events")
            
            return cursor.fetchone()[0]

    def clear_old_events(self, days: int = 30) -> int:
        """Удаляет события старше указанного количества дней."""
        with self._get_connection() as conn:
            conn.execute(
                """
                DELETE FROM events
                WHERE created_at < datetime('now', '-' || ? || ' days')
                """,
                (days,),
            )
            deleted = conn.total_changes
            conn.commit()
            logger.info(f"Удалено {deleted} старых событий")
            return deleted
