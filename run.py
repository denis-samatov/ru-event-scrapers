"""CLI to run parsers and export results.

Usage examples:

  # Telegram: export to ML dataset JSON file
  python -m barband_concierge_service.parsers.run \
      --parser telegram \
      --config configs/telegram/channels.json \
      --export ml-dataset \
      --output data/events.json \
      --city Moscow

  # Yandex Afisha Selenium: print ParsedEvent as JSONL to stdout
  python -m barband_concierge_service.parsers.run --parser selenium --export parsed
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any, AsyncIterator, Dict, List, Optional

from . import create_parser
from .common.adapters import to_ml_dataset_item, to_openroom
from .common.base import ParsedEvent
from dataclasses import asdict


def _load_config_arg(config_arg: Optional[str]) -> Dict[str, Any]:
    """Load configuration from a flexible command-line argument.

    Supports:
    - Path to a JSON file (parsed as a dictionary).
    - Path to a JSON file (parsed as a list, becomes `{"channels_file": ...}`).
    - Path to any other file (passed as `{"config_file": ...}`).
    - Comma-separated key-value pairs (e.g., "key1=value1,key2=value2").

    Args:
        config_arg: The raw string value from the `--config` argument.

    Returns:
        A dictionary of configuration key-value pairs.
    """
    if not config_arg:
        return {}
    p = Path(config_arg)
    if p.exists():
        # If the provided path is a JSON file, decide whether it is a
        # config dict or a channels list; in the latter case, pass as channels_file
        if p.suffix.lower() == ".json":
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    return data
                # Likely a channels list
                return {"channels_file": str(p)}
            except Exception:
                # Treat it as a channels file path for Telegram parser
                return {"channels_file": str(p)}
        # Non-JSON file path: provide as a generic config hint
        return {"config_file": str(p)}
    # Allow simple key=value,key=value inline pairs
    cfg: Dict[str, Any] = {}
    for part in config_arg.split(","):
        if "=" in part:
            k, v = part.split("=", 1)
            cfg[k.strip()] = v.strip()
    return cfg


async def _collect(parser_name: str, config: Dict[str, Any], limit: Optional[int]) -> List[ParsedEvent]:
    """
    Initializes and runs a parser to collect events up to an optional limit.

    Args:
        parser_name: The name of the parser to use (e.g., "telegram").
        config: Configuration dictionary for the parser.
        limit: The maximum number of events to collect.

    Returns:
        A list of ParsedEvent objects.
    """
    parser = create_parser(parser_name, config)
    await parser.initialize()
    try:
        categories = await parser.get_categories()
        results: List[ParsedEvent] = []
        for cat in categories:
            async for ev in parser.scrape_category(cat):
                results.append(ev)
                if limit and len(results) >= limit:
                    return results
        return results
    finally:
        await parser.cleanup()


def _export_parsed(events: List[ParsedEvent], output: Optional[str]) -> None:
    """Exports a list of ParsedEvent objects as JSONL.

    Each line in the output is a JSON-serialized ParsedEvent.

    Args:
        events: The list of events to export.
        output: Optional path to an output file. If omitted, prints to stdout.
    """
    # JSONL of ParsedEvent dicts
    out = sys.stdout if not output else open(output, "w", encoding="utf-8")
    try:
        for ev in events:
            print(json.dumps(asdict(ev), ensure_ascii=False), file=out)
    finally:
        if out is not sys.stdout:
            out.close()


def _export_openroom(events: List[ParsedEvent], output: Optional[str]) -> None:
    """Exports events to a JSON file in OpenRoom format.

    Args:
        events: The list of events to export.
        output: Optional path to an output file. If omitted, prints to stdout.
    """
    items = [to_openroom(ev) for ev in events]
    data = json.dumps(items, ensure_ascii=False, indent=2)
    if not output:
        print(data)
    else:
        Path(output).parent.mkdir(parents=True, exist_ok=True)
        Path(output).write_text(data, encoding="utf-8")


def _export_ml_dataset(events: List[ParsedEvent], output: Optional[str], *, source: str, city: str) -> None:
    """Exports events to a JSON file compatible with the ML service dataset format.

    Args:
        events: The list of events to export.
        output: Optional path to an output file. If omitted, prints to stdout.
        source: The parser name (e.g., "telegram") to embed in the dataset.
        city: The city name to embed in the dataset.
    """
    items = [to_ml_dataset_item(ev, source=source, city=city) for ev in events]
    data = json.dumps(items, ensure_ascii=False, indent=2)
    if not output:
        print(data)
    else:
        Path(output).parent.mkdir(parents=True, exist_ok=True)
        Path(output).write_text(data, encoding="utf-8")


def parse_args() -> argparse.Namespace:
    """Parses and validates command-line arguments.

    Returns:
        An argparse.Namespace object containing the parsed arguments.
    """
    ap = argparse.ArgumentParser(description="Run parsers and export results")
    ap.add_argument("--parser", required=True, choices=["telegram", "selenium"], help="Which parser to run")
    ap.add_argument("--config", help="Path to JSON config file or inline key=value pairs")
    ap.add_argument("--limit", type=int, help="Limit total number of events")
    ap.add_argument("--export", choices=["parsed", "openroom", "ml-dataset"], default="parsed")
    ap.add_argument("--output", help="Output path (stdout if omitted)")
    ap.add_argument("--city", default="Moscow", help="City name for ML dataset export")
    return ap.parse_args()


def main() -> None:
    """Entrypoint for the CLI.

    Parses arguments, runs the specified parser, and exports the results.
    """
    args = parse_args()
    cfg = _load_config_arg(args.config)
    events: List[ParsedEvent] = asyncio.run(_collect(args.parser, cfg, args.limit))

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
