"""Export utilities and summary report generation for MTS Live events."""

from __future__ import annotations

import csv
import json
import logging
from collections import Counter
from datetime import datetime
from pathlib import Path

from .models import Event

logger = logging.getLogger(__name__)


class EventExporter:
    """Export MTS Live ``Event`` objects to CSV, JSONL, or Parquet files."""

    def __init__(self, output_dir: str | Path = "output") -> None:
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def _generate_filename(self, city: str, format_ext: str) -> Path:
        """Generate a timestamped output file path."""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        return self.output_dir / f"mts_afisha_{city}_{timestamp}.{format_ext}"

    def export_to_csv(self, events: list[Event], city: str) -> Path | None:
        """Export events to a UTF-8 CSV file."""
        if not events:
            logger.warning("No events to export to CSV")
            return None

        filepath = self._generate_filename(city, "csv")
        fieldnames = list(events[0].to_dict().keys())

        with filepath.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            for event in events:
                row = event.to_dict()
                if isinstance(row.get("tags"), list):
                    row["tags"] = ", ".join(row["tags"])
                writer.writerow(row)

        logger.info("Exported %s events to CSV: %s", len(events), filepath)
        return filepath

    def export_to_jsonl(self, events: list[Event], city: str) -> Path | None:
        """Export events to a JSON Lines file."""
        if not events:
            logger.warning("No events to export to JSONL")
            return None

        filepath = self._generate_filename(city, "jsonl")

        with filepath.open("w", encoding="utf-8") as f:
            for event in events:
                f.write(json.dumps(event.to_dict(), ensure_ascii=False) + "\n")

        logger.info("Exported %s events to JSONL: %s", len(events), filepath)
        return filepath

    def export_to_parquet(self, events: list[Event], city: str) -> Path | None:
        """Export events to a Parquet file (requires optional ``pandas`` and ``pyarrow``)."""
        if not events:
            logger.warning("No events to export to Parquet")
            return None

        try:
            import pandas as pd
        except ImportError:
            logger.error(
                "Parquet export requires optional dependencies: "
                "pip install 'ru-event-scrapers[parquet]'"
            )
            return None

        filepath = self._generate_filename(city, "parquet")
        data = [event.to_dict() for event in events]
        df = pd.DataFrame(data)
        df.to_parquet(filepath, engine="pyarrow", index=False)

        logger.info("Exported %s events to Parquet: %s", len(events), filepath)
        return filepath

    def export_all(
        self, events: list[Event], city: str, formats: list[str]
    ) -> dict[str, Path | None]:
        """Export events to all requested formats."""
        normalized_formats = [fmt.lower() for fmt in formats]
        results: dict[str, Path | None] = dict.fromkeys(normalized_formats)

        for fmt in normalized_formats:
            try:
                if fmt == "csv":
                    results[fmt] = self.export_to_csv(events, city)
                elif fmt == "jsonl":
                    results[fmt] = self.export_to_jsonl(events, city)
                elif fmt == "parquet":
                    results[fmt] = self.export_to_parquet(events, city)
                else:
                    logger.warning("Unsupported export format: %s", fmt)
            except Exception:
                logger.exception("Failed to export events in format '%s'", fmt)
                results[fmt] = None

        return results


class ReportGenerator:
    """Build plain-text summary reports from scraped MTS Live events."""

    @staticmethod
    def generate_summary(events: list[Event], region: str) -> str:
        """Return a formatted summary including category and top-venue counts."""
        if not events:
            return f"No events collected for region: {region}"

        categories = Counter((event.category or "uncategorized") for event in events)
        places = Counter(
            event.place for event in events if event.place and event.place != "Место не указано"
        )

        lines = [
            "================================================",
            "           MTS LIVE SCRAPE SUMMARY              ",
            "================================================",
            f"Region: {region.upper()}",
            f"Total events: {len(events)}",
            f"Generated at: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            "",
            "Categories:",
        ]
        for category, count in categories.most_common():
            lines.append(f"  {category:<30} {count:>6}")

        lines.extend(["", "Top venues:"])
        if places:
            for place, count in places.most_common(10):
                lines.append(f"  {place:<30} {count:>6}")
        else:
            lines.append("  No venue data available")

        lines.extend(
            [
                "",
                f"Events with images: {sum(1 for e in events if e.image_url)}",
                f"Events with tags:   {sum(1 for e in events if e.tags)}",
            ]
        )
        return "\n".join(lines)
