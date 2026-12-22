# MTS Live Scraper

HTTP + BeautifulSoup scraper for [live.mts.ru](https://live.mts.ru) supporting regional category crawling, pagination detection, optional detail fetching, SQLite deduplication, and multi-format export (`CSV`, `JSONL`, `Parquet`).

## Unified CLI (`ru-event-scrapers`)

```bash
ru-event-scrapers \
  --parser mts \
  --config region=moscow,max_categories=2,max_pages=1 \
  --export parsed \
  --output output/mts_events.jsonl
```

### Unified Adapter Configuration Keys

| Key | Type | Default | Description |
| --- | --- | --- | --- |
| `region` | `str` | `moscow` | Regional slug on `live.mts.ru` |
| `base_url` | `str` | `https://live.mts.ru` | Base site URL |
| `delay` | `float` | `1.0` | Delay between detail page requests (seconds) |
| `request_timeout` | `float` | `10.0` | HTTP request timeout (seconds) |
| `retry_total` | `int` | `3` | Maximum urllib3 retry attempts |
| `max_categories` | `int \| None` | `None` | Cap on categories crawled |
| `max_pages` | `int \| None` | `None` | Cap on paginated listing pages per category |
| `fetch_details` | `bool` | `false` | Fetch individual event pages for tags and descriptions |
| `use_tqdm` | `bool` | `false` | Enable `tqdm` progress bars |

## Standalone CLI (`mts-live-scraper`)

Includes built-in SQLite deduplication, summary reports, and export to CSV/JSONL/Parquet:

```bash
mts-live-scraper --region kazan --fetch-details --max-pages 2 --formats csv jsonl
mts-live-scraper --stats
mts-live-scraper --cleanup --cleanup-days 60
```

## Optional Dependencies

- Progress bars: `pip install -e ".[mts]"` (`tqdm`)
- Parquet export: `pip install -e ".[parquet]"` (`pandas`, `pyarrow`)

## Limitations

- Site CSS class names may change over time and require selector updates.
- Keep reasonable request delays enabled to avoid rate limiting.
