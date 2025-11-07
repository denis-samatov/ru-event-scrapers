"""Экспорт и отчеты для событий МТС Live."""

import csv
import json
import logging
from pathlib import Path
from typing import List
from datetime import datetime
from collections import Counter

from .models import Event

logger = logging.getLogger(__name__)


class EventExporter:
    """Экспорт событий в различные форматы."""

    def __init__(self, output_dir: str = "output"):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
    
    def _generate_filename(self, city: str, format_ext: str) -> Path:
        """Генерация имени файла с временной меткой."""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"mts_afisha_{city}_{timestamp}.{format_ext}"
        return self.output_dir / filename
    
    def export_to_csv(self, events: List[Event], city: str) -> Path:
        """
        Экспорт событий в CSV формат.
        
        Args:
            events: Список событий
            city: Название города для имени файла
            
        Returns:
            Path к созданному файлу
        """
        if not events:
            logger.warning("Нет событий для экспорта в CSV")
            return None

        filepath = self._generate_filename(city, "csv")

        fieldnames = list(events[0].to_dict().keys())

        with open(filepath, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()

            for event in events:
                row = event.to_dict()
                if isinstance(row.get("tags"), list):
                    row["tags"] = ", ".join(row["tags"])
                writer.writerow(row)

        logger.info(f"CSV экспорт завершен: {filepath} ({len(events)} событий)")
        return filepath
    
    def export_to_jsonl(self, events: List[Event], city: str) -> Path:
        """
        Экспорт событий в JSONL формат (JSON Lines).
        Каждая строка - отдельный JSON объект.
        
        Args:
            events: Список событий
            city: Название города для имени файла
            
        Returns:
            Path к созданному файлу
        """
        if not events:
            logger.warning("Нет событий для экспорта в JSONL")
            return None

        filepath = self._generate_filename(city, "jsonl")

        with open(filepath, "w", encoding="utf-8") as f:
            for event in events:
                json_line = json.dumps(event.to_dict(), ensure_ascii=False)
                f.write(json_line + "\n")

        logger.info(f"JSONL экспорт завершен: {filepath} ({len(events)} событий)")
        return filepath
    
    def export_to_parquet(self, events: List[Event], city: str) -> Path:
        """
        Экспорт событий в Parquet формат (требует pandas и pyarrow).
        
        Args:
            events: Список событий
            city: Название города для имени файла
            
        Returns:
            Path к созданному файлу
        """
        if not events:
            logger.warning("Нет событий для экспорта в Parquet")
            return None

        try:
            import pandas as pd
        except ImportError:
            logger.error("Для экспорта в Parquet требуется установить pandas и pyarrow")
            return None

        filepath = self._generate_filename(city, "parquet")

        data = [event.to_dict() for event in events]
        df = pd.DataFrame(data)
        df.to_parquet(filepath, engine="pyarrow", index=False)

        logger.info(f"Parquet экспорт завершен: {filepath} ({len(events)} событий)")
        return filepath
    
    def export_all(self, events: List[Event], city: str, formats: List[str]) -> dict:
        """
        Экспорт во все указанные форматы.
        
        Args:
            events: Список событий
            city: Название города
            formats: Список форматов ('csv', 'jsonl', 'parquet')
            
        Returns:
            Словарь с путями к созданным файлам
        """
        normalized_formats = [fmt.lower() for fmt in formats]
        results = {fmt: None for fmt in normalized_formats}

        for fmt in normalized_formats:
            try:
                if fmt == "csv":
                    results[fmt] = self.export_to_csv(events, city)
                elif fmt == "jsonl":
                    results[fmt] = self.export_to_jsonl(events, city)
                elif fmt == "parquet":
                    results[fmt] = self.export_to_parquet(events, city)
                else:
                    logger.warning(f"Неизвестный формат экспорта: {fmt}")
            except Exception as e:
                logger.error(f"Ошибка экспорта в {fmt}: {e}", exc_info=True)
                results[fmt] = None

        return results


class ReportGenerator:
    """Генератор текстовых отчетов."""

    @staticmethod
    def generate_summary(events: List[Event], region: str) -> str:
        """Возвращает сводку по собранным событиям."""
        if not events:
            return f"Нет событий для региона: {region}"

        categories = Counter((event.category or "не указано") for event in events)
        places = Counter(event.place for event in events if event.place and event.place != "Место не указано")

        report_lines = [
            "╔════════════════════════════════════════════╗",
            "║      ОТЧЕТ О ПАРСИНГЕ МТС LIVE            ║",
            "╚════════════════════════════════════════════╝",
            "",
            f"Регион: {region.upper()}",
            f"Собрано событий: {len(events)}",
            f"Дата парсинга: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            "",
            "┌─ СТАТИСТИКА ПО КАТЕГОРИЯМ ─────────────────┐",
        ]

        for category, count in categories.most_common():
            report_lines.append(f"│ {category:<30} {count:>8} │")

        report_lines.extend(
            [
                "└────────────────────────────────────────────┘",
                "",
                "┌─ ТОП ПЛОЩАДОК ─────────────────────────────┐",
            ]
        )

        if places:
            for place, count in places.most_common(10):
                report_lines.append(f"│ {place:<30} {count:>8} │")
        else:
            report_lines.append("│ НЕТ ДАННЫХ ПО ПЛОЩАДКАМ               │")

        report_lines.extend(
            [
                "└────────────────────────────────────────────┘",
                "",
                f"События с изображениями: {sum(1 for e in events if e.image_url)}",
                f"События с тегами: {sum(1 for e in events if e.tags)}",
            ]
        )

        return "\n".join(report_lines)
