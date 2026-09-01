# Parsers Module

This module contains a collection of parsers designed to scrape event information from various sources. It provides a common framework and concrete implementations for scraping, parsing, and exporting event data.

## Purpose

The primary purpose of this module is to provide a unified interface for scraping events from different websites and services. It is used by the concierge service to collect event data and store it in a structured format.

## Project Structure

The project is organized into the following modules:

| Module            | Description                                               |
| ----------------- | --------------------------------------------------------- |
| `common/`         | Base interfaces, data models, and utility functions.      |
| `telegram_parser/`| A parser for scraping public Telegram channels.           |
| `yandex_parser/`  | A Selenium-based parser for Yandex Afisha.                |
| `mts_parser/`     | Reserved for the upcoming MTS integration.                |
| `run.py`          | A command-line interface for running the parsers.         |

## Setup

To use the parsers, you need to install the required dependencies. You can install them using `pip`:

```bash
pip install -r requirements.txt
```

If there is no `requirements.txt` file, you will need to install the dependencies for each parser manually.

### Telegram Parser Dependencies

- `requests`
- `beautifulsoup4`

### Yandex Afisha Parser Dependencies

- `selenium`
- `undetected-chromedriver`

## Usage

This repository is designed to be consumed as a git submodule of a parent project (for
example, mounted at `event_parser/` in [`barband-concierge-service`](https://github.com/denis-samatov/barband-concierge-service)),
not installed as a standalone pip package. The import paths below assume that mount point;
adjust them to match wherever the submodule is checked out in your project.

You can use the parsers in two ways: programmatically or through the command-line interface (CLI).

### Programmatic Usage

To use the parsers programmatically, you can use the `create_parser` function to create a parser instance and then call its methods to scrape and parse events.

```python
import asyncio
from event_parser import create_parser

async def main():
    parser = create_parser(
        "telegram",
        {"channels_file": "configs/telegram/channels.json", "max_messages_per_channel": 10},
    )
    await parser.initialize()
    channels = await parser.get_categories()
    if channels:
        async for event in parser.scrape_category(channels[0]):
            print(event)
            break
    await parser.cleanup()

asyncio.run(main())
```

All parsers yield `ParsedEvent` dataclasses and honor the same lifecycle (`initialize` / `cleanup` / `get_categories` / `scrape_category`).

### CLI Usage

The CLI wrapper allows you to run the parsers from the command line and export the results to a file.

```bash
# Export Telegram events to ML dataset JSON
python -m event_parser.run \
  --parser telegram \
  --config configs/telegram/channels.json \
  --export ml-dataset \
  --output data/events.json

# Fetch Yandex Afisha events with detailed pages
env PARSER_HEADLESS=false \  # optional override
python -m event_parser.run \
  --parser selenium \
  --config parse_event_details=true,max_events_for_details=5 \
  --export parsed
```

### Export Formats

The CLI supports the following export formats:

- `parsed`: A JSONL stream of `ParsedEvent` objects.
- `openroom`: An OpenRoom-like payload for concierge integration.
- `ml-dataset`: A format that matches the `ml_service` dataset schema (`data/events.json`).

## Configuration

Refer to the README file in each parser's directory for specific configuration options.
