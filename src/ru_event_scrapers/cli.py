"""Unified CLI to run event scrapers and export normalized results."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any

from . import __version__, create_parser
from .common.adapters import to_ml_dataset_item, to_openroom
from .common.base import ParsedEvent
from .common.exceptions import DependencyError, ParserError

PARSER_CHOICES = ("telegram", "yandex", "selenium", "mts")
EXPORT_CHOICES = ("parsed", "openroom", "ml-dataset")


def _load_config_arg(config_arg: str | None) -> dict[str, Any]:
    """Load scraper configuration from a file path or inline ``k=v,k=v`` string."""
    if not config_arg:
        return {}
    path = Path(config_arg)
    if path.exists():
        if path.suffix.lower() == ".json":
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return {"channels_file": str(path)}
            if isinstance(data, dict):
                return data
            return {"channels_file": str(path)}
        return {"config_file": str(path)}

    cfg: dict[str, Any] = {}
    for part in config_arg.split(","):
        if "=" in part:
            key, value = part.split("=", 1)
            cfg[key.strip()] = value.strip()
    return cfg


async def _collect(
    parser_name: str,
    config: dict[str, Any],
    limit: int | None,
) -> list[ParsedEvent]:
    """Initialize a scraper, collect up to ``limit`` events, and clean up."""
    parser = create_parser(parser_name, config)
    await parser.initialize()
    try:
        categories = await parser.get_categories()
        results: list[ParsedEvent] = []
        for category in categories:
            async for event in parser.scrape_category(category):
                results.append(event)
                if limit is not None and limit > 0 and len(results) >= limit:
                    return results
        return results
    finally:
        await parser.cleanup()


def _export_parsed(events: list[ParsedEvent], output: str | None) -> None:
    """Export ``ParsedEvent`` records as JSON Lines."""
    if not output:
        for event in events:
            print(json.dumps(asdict(event), ensure_ascii=False))
        return

    out_path = Path(output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as out:
        for event in events:
            out.write(json.dumps(asdict(event), ensure_ascii=False) + "\n")


def _export_openroom(events: list[ParsedEvent], output: str | None) -> None:
    """Export events formatted as OpenRoom JSON payloads."""
    items = [to_openroom(event) for event in events]
    payload = json.dumps(items, ensure_ascii=False, indent=2)
    if not output:
        print(payload)
        return

    out_path = Path(output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(payload, encoding="utf-8")


def _export_ml_dataset(
    events: list[ParsedEvent],
    output: str | None,
    *,
    source: str,
    city: str,
) -> None:
    """Export events formatted for the ML recommendation dataset schema."""
    items = [to_ml_dataset_item(event, source=source, city=city) for event in events]
    payload = json.dumps(items, ensure_ascii=False, indent=2)
    if not output:
        print(payload)
        return

    out_path = Path(output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(payload, encoding="utf-8")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments for ``ru-event-scrapers``."""
    ap = argparse.ArgumentParser(
        prog="ru-event-scrapers",
        description="Run Russian event scrapers and export normalized event data.",
    )
    ap.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    ap.add_argument(
        "--parser",
        required=True,
        choices=PARSER_CHOICES,
        help="Scraper to run ('selenium' is an alias for 'yandex')",
    )
    ap.add_argument(
        "--config",
        help="Path to JSON config/channels file or inline key=value pairs",
    )
    ap.add_argument("--limit", type=int, help="Maximum total number of events to collect")
    ap.add_argument(
        "--export",
        choices=EXPORT_CHOICES,
        default="parsed",
        help="Export format (default: parsed)",
    )
    ap.add_argument("--output", help="Output file path (writes to stdout if omitted)")
    ap.add_argument("--city", default="Moscow", help="City name for ml-dataset export")
    return ap.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    """Entry point for the ``ru-event-scrapers`` console script."""
    args = parse_args(argv)
    cfg = _load_config_arg(args.config)
    try:
        events = asyncio.run(_collect(args.parser, cfg, args.limit))
    except (DependencyError, ParserError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc

    if args.export == "parsed":
        _export_parsed(events, args.output)
    elif args.export == "openroom":
        _export_openroom(events, args.output)
    elif args.export == "ml-dataset":
        _export_ml_dataset(events, args.output, source=args.parser, city=args.city)
    else:
        raise SystemExit(f"Unsupported export: {args.export}")


if __name__ == "__main__":
    main()
