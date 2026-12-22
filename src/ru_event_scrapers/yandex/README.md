# Yandex Afisha Scraper

Selenium-based scraper for Yandex Afisha built on `undetected-chromedriver`. Optional browser dependencies are imported lazily inside `initialize()`, so importing this module does not require Selenium to be installed.

## Installation

```bash
pip install -e ".[yandex]"
```

## CLI

```bash
# Basic headless run
ru-event-scrapers --parser yandex --export parsed

# Visible browser with event detail enrichment
ru-event-scrapers \
  --parser yandex \
  --config headless=false,parse_event_details=true,max_events_for_details=5 \
  --export parsed
```

`--parser selenium` is kept as a backward-compatible alias for `--parser yandex`.

## Configuration Keys

| Key | Type | Default | Description |
| --- | --- | --- | --- |
| `base_url` | `str` | `https://afisha.yandex.ru/moscow` | Root Yandex Afisha city URL |
| `user_agent` | `str` | Chrome desktop UA | Custom browser `User-Agent` string |
| `headless` | `bool` | `true` | Run Chrome in `--headless=new` mode |
| `max_categories` | `int \| None` | `None` | Maximum number of categories to scrape |
| `parse_selections` | `bool` | `true` | Traverse curated selection pages per category |
| `parse_event_details` | `bool` | `false` | Open individual event pages for extended metadata |
| `max_events_for_details` | `int` | `10` | Cap on detailed event page fetches per category |

## Output

Each card produces a `ParsedEvent`. When `parse_event_details=true`, events are enriched with `full_title`, `full_description`, `prices`, `dates`, and `has_schedule`.
