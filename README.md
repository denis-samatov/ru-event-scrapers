# Parsers Module

Common framework + concrete scrapers used by the concierge service.

## Components

| Module | Description |
| --- | --- |
| `common/` | Base interfaces, retry helper, text utilities, adapters |
| `telegram_parser/` | Scrapes public Telegram channel summaries |
| `yandex_parser/` | Selenium-based Yandex Afisha scraper |
| `mts_parser/` | Reserved for the upcoming MTS integration |

## Programmatic Usage

```python
import asyncio
from barband_concierge_service.parsers import create_parser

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

All parsers yield `ParsedEvent` dataclasses and honour the same lifecycle (`initialize / cleanup / get_categories / scrape_category`).

## CLI Wrapper

```bash
# Export Telegram events to ML dataset JSON
python -m barband_concierge_service.parsers.run \
  --parser telegram \
  --config configs/telegram/channels.json \
  --export ml-dataset \
  --output data/events.json

# Fetch Yandex Afisha events with detailed pages
env PARSER_HEADLESS=false \  # optional override
python -m barband_concierge_service.parsers.run \
  --parser selenium \
  --config parse_event_details=true,max_events_for_details=5 \
  --export parsed
```

Exports:

- `parsed` – JSONL stream of `ParsedEvent`
- `openroom` – OpenRoom-like payload for concierge integration
- `ml-dataset` – matches `ml_service` dataset schema (`data/events.json`)

## Dependencies

Install platform requirements before launching scrapers:

- Telegram: `requests`, `beautifulsoup4` (falls back to builtin HTML parser if `lxml` unavailable)
- Yandex Selenium: `selenium`, `undetected-chromedriver`

Refer to per-parser READMEs for configuration specifics.

