"""Standalone command-line interface for the MTS Live scraper."""

from __future__ import annotations

import argparse
import logging
import sys

from .exporters import EventExporter, ReportGenerator
from .models import Event
from .parser import MTSLiveParser
from .settings import MTSSettingsConfig
from .storage import EventStorage


def setup_logging(verbose: bool = False, log_file: str = "mts_parser.log") -> None:
    """Configure console and optional file logging."""
    handlers: list[logging.Handler] = [logging.StreamHandler(sys.stdout)]
    if log_file:
        handlers.append(logging.FileHandler(log_file, encoding="utf-8"))

    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        handlers=handlers,
    )


def create_parser() -> argparse.ArgumentParser:
    """Build and return the argument parser for ``mts-live-scraper``."""
    parser = argparse.ArgumentParser(description="Scrape events from live.mts.ru")
    parser.add_argument("--region", default="moscow", help="Target region slug (default: moscow)")
    parser.add_argument(
        "--fetch-details",
        action="store_true",
        help="Fetch individual event pages for descriptions and tags",
    )
    parser.add_argument("--max-pages", type=int, help="Maximum pages to crawl per category")
    parser.add_argument(
        "--delay",
        type=float,
        default=1.0,
        help="Delay between event detail requests in seconds (default: 1.0)",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=10.0,
        help="HTTP request timeout in seconds (default: 10.0)",
    )
    parser.add_argument(
        "--retries",
        type=int,
        default=3,
        help="Maximum HTTP retry attempts (default: 3)",
    )
    parser.add_argument(
        "--storage",
        default="mts_live_events.db",
        help="SQLite database path (default: mts_live_events.db)",
    )
    parser.add_argument(
        "--output-dir",
        default="output",
        help="Directory for exported files (default: output)",
    )
    parser.add_argument(
        "--formats",
        nargs="+",
        default=["csv", "jsonl"],
        choices=["csv", "jsonl", "parquet"],
        help="Export formats (default: csv jsonl)",
    )
    parser.add_argument("--no-export", action="store_true", help="Skip writing export files")
    parser.add_argument("--stats", action="store_true", help="Print SQLite storage stats and exit")
    parser.add_argument("--cleanup", action="store_true", help="Delete events older than N days")
    parser.add_argument(
        "--cleanup-days",
        type=int,
        default=30,
        help="Retention period in days for --cleanup (default: 30)",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="Enable debug logging")
    return parser


def _store_events(storage: EventStorage, events: list[Event]) -> list[Event]:
    """Persist events in SQLite and return only newly inserted items."""
    return [event for event in events if storage.add_event(event)]


def show_stats(storage: EventStorage) -> None:
    """Print stored event counts to stdout."""
    total = storage.get_event_count()
    print("\n" + "=" * 60)
    print("STORAGE STATISTICS")
    print("=" * 60)
    print(f"Total events: {total}")
    if total:
        print("\nBy region:")
        for region in ("moscow", "saint-petersburg", "novosibirsk", "kazan"):
            count = storage.get_event_count(region)
            if count:
                print(f"  {region:20} {count:>6}")
    print("=" * 60 + "\n")


def cleanup_old_events(storage: EventStorage, days: int) -> None:
    """Delete expired events from SQLite and report the deleted count."""
    deleted = storage.clear_old_events(days)
    print(f"Deleted {deleted} events older than {days} days")


def run(args: argparse.Namespace) -> None:
    """Execute the standalone MTS Live CLI workflow."""
    setup_logging(verbose=args.verbose)
    logger = logging.getLogger("ru_event_scrapers.mts.cli")

    storage = EventStorage(args.storage)
    if args.stats:
        show_stats(storage)
        return
    if args.cleanup:
        cleanup_old_events(storage, args.cleanup_days)
        return

    config = MTSSettingsConfig(
        region=args.region,
        delay=args.delay,
        request_timeout=args.timeout,
        retry_total=args.retries,
    )
    parser = MTSLiveParser(config=config)
    logger.info(
        "Starting MTS Live scrape: region=%s fetch_details=%s max_pages=%s",
        args.region,
        args.fetch_details,
        args.max_pages or "all",
    )

    events = parser.parse_all_categories(
        fetch_details=args.fetch_details,
        max_pages=args.max_pages,
    )
    if not events:
        logger.warning("No events collected")
        return

    new_events = _store_events(storage, events)
    logger.info("Collected %s events (%s new)", len(events), len(new_events))
    report_source = new_events if new_events else events

    if not args.no_export:
        exporter = EventExporter(args.output_dir)
        export_results = exporter.export_all(report_source, args.region, args.formats)
        print("\nExport results:")
        for fmt, path in export_results.items():
            status = str(path) if path else "failed"
            print(f"  {fmt.upper():8} -> {status}")

    print("\n" + ReportGenerator.generate_summary(report_source, args.region))


def main() -> None:
    """Entry point for the ``mts-live-scraper`` console script."""
    args = create_parser().parse_args()
    try:
        run(args)
    except KeyboardInterrupt:
        print("\nScraping interrupted by user")
    except Exception as exc:  # pragma: no cover - defensive top-level guard
        logging.getLogger("ru_event_scrapers.mts.cli").error(
            "Fatal error: %s", exc, exc_info=True
        )
        sys.exit(1)


if __name__ == "__main__":
    main()
