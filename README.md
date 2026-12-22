# ru-event-scrapers

[![CI](https://github.com/denis-samatov/ru-event-scrapers/actions/workflows/ci.yml/badge.svg)](https://github.com/denis-samatov/ru-event-scrapers/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Ruff](https://img.shields.io/badge/code%20style-ruff-000000.svg)](https://github.com/astral-sh/ruff)
[![mypy: strict](https://img.shields.io/badge/mypy-strict-blue.svg)](https://mypy-lang.org/)

A unified, typed Python scraping framework for collecting structured event data from Russian event platforms: **public Telegram channels**, **Yandex Afisha**, and **MTS Live**.

All scrapers implement a single async lifecycle (`BaseParser`), yield normalized `ParsedEvent` dataclasses, and share downstream adapters for JSONL, OpenRoom, and ML recommendation datasets.

## Supported Sources

| Source | CLI `--parser` | Backend | Optional Extra | Detail Pages |
| --- | --- | --- | --- | --- |
| **Telegram Channels** | `telegram` | `requests` + `BeautifulSoup` (`t.me/s/<channel>`) | `ru-event-scrapers[telegram]` (`lxml`) | No |
| **Yandex Afisha** | `yandex` (alias: `selenium`) | `selenium` + `undetected-chromedriver` | `ru-event-scrapers[yandex]` | Yes |
| **MTS Live** | `mts` | `requests` + `BeautifulSoup` (`live.mts.ru`) | `ru-event-scrapers[mts]` (`tqdm`), `ru-event-scrapers[parquet]` | Yes |

## Architecture

```mermaid
flowchart LR
    CLI["CLI (ru-event-scrapers / mts-live-scraper)"] --> Factory["create_parser(name, config)"]
    Factory --> Base["BaseParser (async lifecycle)"]
    Base --> TG["TelegramChannelParser"]
    Base --> YA["SeleniumAfishaParser"]
    Base --> MTS["MTSParser -> MTSLiveParser"]
    TG --> Event["ParsedEvent"]
    YA --> Event
    MTS --> Event
    Event --> Adapters["Adapters (parsed JSONL / openroom / ml-dataset)"]
    MTS --> Storage["MTS EventStorage (SQLite) & Exporters (CSV / JSONL / Parquet)"]
```

## Quick Start

### Installation

Using `pip`:

```bash
# Core package (Telegram + MTS Live HTTP scrapers)
pip install -e .

# With optional extras
pip install -e ".[telegram,mts]"          # lxml parser + tqdm progress bars
pip install -e ".[yandex]"                # Selenium + undetected-chromedriver
pip install -e ".[parquet]"               # pandas + pyarrow for MTS Parquet export
pip install -e ".[all]"                   # everything
```

Using `uv`:

```bash
uv pip install -e ".[dev,telegram,mts]"
```

### Run from the CLI

```bash
# Scrape public Telegram channels into an ML dataset JSON file
ru-event-scrapers \
  --parser telegram \
  --config examples/telegram_channels.example.json \
  --export ml-dataset \
  --city Moscow \
  --limit 25 \
  --output output/events.json

# Scrape MTS Live (limited to 1 category and 1 page) as JSONL
ru-event-scrapers \
  --parser mts \
  --config region=moscow,max_categories=1,max_pages=1 \
  --export parsed \
  --output output/mts_events.jsonl

# Scrape Yandex Afisha with a visible browser and event detail enrichment
ru-event-scrapers \
  --parser yandex \
  --config headless=false,parse_event_details=true,max_events_for_details=5 \
  --export parsed
```

Or run the standalone MTS Live CLI with SQLite deduplication and summary reports:

```bash
mts-live-scraper --region kazan --max-pages 2 --formats csv jsonl
mts-live-scraper --stats
mts-live-scraper --cleanup --cleanup-days 60
```

You can also invoke the package via `python -m ru_event_scrapers --help`.

### Programmatic Usage

```python
import asyncio
from ru_event_scrapers import create_parser


async def main() -> None:
    parser = create_parser(
        "telegram",
        {
            "channels_file": "examples/telegram_channels.example.json",
            "max_messages_per_channel": 10,
        },
    )
    await parser.initialize()
    try:
        for category in await parser.get_categories():
            async for event in parser.scrape_category(category):
                print(event.title, event.url, event.price)
    finally:
        await parser.cleanup()


asyncio.run(main())
```

### Standalone MTS Live Usage (with SQLite Deduplication)

```python
from ru_event_scrapers.mts import EventExporter, EventStorage, MTSLiveParser, MTSSettingsConfig

config = MTSSettingsConfig(region="moscow", delay=1.0, use_tqdm=False)
parser = MTSLiveParser(config=config)
events = parser.parse_all_categories(fetch_details=False, max_pages=1)

storage = EventStorage("output/mts_live_events.db")
new_events = [event for event in events if storage.add_event(event)]

exporter = EventExporter("output")
exporter.export_all(new_events, "moscow", ["csv", "jsonl"])
```

## CLI Reference (`ru-event-scrapers`)

| Flag | Description | Default |
| --- | --- | --- |
| `--parser` | Scraper to run: `telegram`, `yandex`, `selenium` (alias), `mts` | *required* |
| `--config` | Path to a JSON config/channels file or inline `key=value,key=value` pairs | none |
| `--limit` | Maximum number of events to collect across categories | unlimited |
| `--export` | Output format: `parsed`, `openroom`, `ml-dataset` | `parsed` |
| `--output` | Output file path (writes to stdout if omitted) | stdout |
| `--city` | City name embedded in `ml-dataset` exports | `Moscow` |
| `--version` | Show installed package version and exit | — |

### Export Formats

- `parsed`: JSON Lines stream of serialized `ParsedEvent` records.
- `openroom`: JSON array formatted for OpenRoom concierge API payloads.
- `ml-dataset`: JSON array matching the ML recommendation service dataset schema (`id`, `name`, `description`, `price_min`, `price_max`, `currency`, `source`, `city`, `raw`).

## Project Structure

```text
ru-event-scrapers/
├── .github/workflows/ci.yml
├── examples/
│   └── telegram_channels.example.json
├── src/ru_event_scrapers/
│   ├── __init__.py          # Lazy parser registry & create_parser() factory
│   ├── __main__.py          # python -m ru_event_scrapers entry point
│   ├── cli.py               # Unified CLI
│   ├── common/              # BaseParser, ParsedEvent, config/text/retry/adapters
│   ├── telegram/            # Public Telegram channel scraper + README
│   ├── yandex/              # Yandex Afisha Selenium scraper + README
│   └── mts/                 # MTS Live scraper, async adapter, SQLite store, exporters + README
├── tests/                   # Fully offline unit test suite
├── CHANGELOG.md
├── CONTRIBUTING.md
├── LICENSE
├── pyproject.toml
└── README.md
```

## Development & Testing

All tests are strictly offline (no live network requests or browser launches):

```bash
ruff check src tests
ruff format --check src tests
mypy src
pytest -v --cov=ru_event_scrapers --cov-report=term-missing
```

## Documentation

- [Telegram Scraper Guide](src/ru_event_scrapers/telegram/README.md)
- [Yandex Afisha Scraper Guide](src/ru_event_scrapers/yandex/README.md)
- [MTS Live Scraper Guide](src/ru_event_scrapers/mts/README.md)
- [Contributing Guidelines](CONTRIBUTING.md)
- [Changelog](CHANGELOG.md)

## Responsible Scraping Notice

Use these scrapers responsibly and in compliance with each platform's terms of service, `robots.txt`, and applicable law. Keep reasonable request delays enabled and avoid overloading target services.

## License

MIT License — see [LICENSE](LICENSE).
