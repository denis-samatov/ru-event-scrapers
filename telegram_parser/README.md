# Telegram Parser

Scrapes public Telegram channel summary pages (`https://t.me/s/<channel>`) and
emits `ParsedEvent` objects.

## CLI

```bash
python -m barband_concierge_service.parsers.run \
  --parser telegram \
  --config configs/telegram/channels.json \
  --export ml-dataset \
  --output data/events.json
```

## Configuration Keys (`--config`)

| Key | Type | Description |
| --- | --- | --- |
| `channels_file` | str | Path to JSON list of channels (`[{"name": "channel", "title": "..."}, ...]`) |
| `user_agent` | str | Override HTTP user-agent header |
| `max_channels` | int | Limit number of channels processed |
| `max_messages_per_channel` | int | Cap messages per channel (default 20) |

## Dependencies

- `requests`
- `beautifulsoup4` (falls back to builtin HTML parser if `lxml` missing)

## Output

Each message becomes a `ParsedEvent` with title, URL, summary, optional image, date and price extraction.

