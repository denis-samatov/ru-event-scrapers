# Telegram Channel Scraper

Scrapes public Telegram channel web previews (`https://t.me/s/<channel>`) and yields `ParsedEvent` records.

## CLI

```bash
ru-event-scrapers \
  --parser telegram \
  --config examples/telegram_channels.example.json \
  --export ml-dataset \
  --output output/events.json
```

## Configuration Keys

| Key | Type | Default | Description |
| --- | --- | --- | --- |
| `channels_file` | `str` | `configs/telegram/channels.json` | Path to JSON list of channels (`[{"name": "channel", "title": "..."}]`) |
| `user_agent` | `str` | Chrome desktop UA | Custom HTTP `User-Agent` header |
| `max_channels` | `int \| None` | `None` | Maximum number of channels to scrape |
| `max_messages_per_channel` | `int` | `20` | Maximum messages yielded per channel |

## Dependencies

- Core: `requests`, `beautifulsoup4`
- Optional: `lxml` (`pip install -e ".[telegram]"`) — falls back to Python's built-in `html.parser` when absent.

## Output

Each non-empty message produces a `ParsedEvent` containing `title`, `url`, `category` (channel handle), `description`, optional `date` (ISO 8601), `image` URL, and regex-extracted `price`.
