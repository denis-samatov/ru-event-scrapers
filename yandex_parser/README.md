# Yandex Afisha Selenium Parser

Headless Chrome scraper built on `undetected-chromedriver` for Yandex Afisha.

## CLI

```bash
# Basic fetch
python -m barband_concierge_service.parsers.run --parser selenium --export parsed

# With event detail enrichment
env HEADLESS=false \  # optional to run visible browser
python -m barband_concierge_service.parsers.run \
  --parser selenium \
  --config parse_event_details=true,max_events_for_details=5 \
  --export parsed
```

## Configuration Keys (`--config`)

| Key | Type | Description |
| --- | --- | --- |
| `base_url` | str | Root Afisha URL (default `https://afisha.yandex.ru/moscow`) |
| `user_agent` | str | Custom browser user-agent |
| `headless` | bool | Toggle headless Chrome |
| `max_categories` | int | Limit number of categories |
| `parse_selections` | bool | Traverse Afisha selections (default true) |
| `parse_event_details` | bool | Load individual event pages for extended info |
| `max_events_for_details` | int | Cap on detailed page fetches |

## Dependencies

- `selenium`
- `undetected-chromedriver`

## Output

`ParsedEvent` entries include scraped metadata; optional detail fetch enriches with `full_description`, price lists and schedules.

