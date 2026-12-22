"""Offline tests for MTS Live parser, storage, exporters, and async adapter."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from bs4 import BeautifulSoup

from ru_event_scrapers.mts import (
    Event,
    EventExporter,
    EventStorage,
    MTSLiveParser,
    MTSParser,
    MTSSettingsConfig,
    ReportGenerator,
)

CATEGORY_HTML = """
<html><body>
  <nav>
    <a href="/moscow/concert">Concerts</a>
    <a href="/moscow/theatre">Theatre</a>
    <a href="/moscow/concert">Duplicate Concerts</a>
    <a href="/spb/cinema">Other Region</a>
  </nav>
</body></html>
"""

CARD_HTML = """
<article class="AnnouncementPreview_root">
  <a class="AnnouncementPreviewImage_root__MnoOp" href="/moscow/events/rock-night">
    <img class="AnnouncementPreviewImage_image__WPbIb" src="https://cdn.mts.ru/rock.jpg" />
  </a>
  <div class="AnnouncementPreviewContent_titleContainer__yxLjU">
    <a href="/moscow/events/rock-night">Rock Night</a>
  </div>
  <time class="AnnouncementPreviewContent_dateTime__9_Avp">28 December, 19:00</time>
  <a href="/moscow/places/arena">Main Arena</a>
  <div class="flex flex-wrap items-center gap-2 mb-1"><a>от 2\xa0500\xa0₽</a></div>
</article>
"""

PAGINATION_HTML = """
<html><body>
  <nav aria-label="pagination">
    <a href="/moscow/concert">1</a>
    <a href="/moscow/concert?page=2">2</a>
    <a href="/moscow/concert?page=7">7</a>
  </nav>
</body></html>
"""


def _make_event(name: str = "Concert A", url: str = "https://live.mts.ru/e/1") -> Event:
    return Event(
        name=name,
        url=url,
        date="28 Dec, 19:00",
        place="Main Arena",
        price="от 2500 ₽",
        image_url="https://cdn.mts.ru/a.jpg",
        tags=["Music"],
        category="concert",
        region="moscow",
    )


def test_event_id_is_deterministic_and_serializes() -> None:
    first = _make_event()
    second = _make_event()
    assert first.event_id == second.event_id
    payload = first.to_dict()
    assert payload["event_id"] == first.event_id
    assert payload["tags"] == ["Music"]


def test_mts_normalize_price_and_parse_card() -> None:
    parser = MTSLiveParser(MTSSettingsConfig(use_tqdm=False))
    assert parser.normalize_price("от 1\xa0000\xa0₽") == "от 1000 ₽"

    soup = BeautifulSoup(CARD_HTML, "html.parser")
    card = soup.find("article")
    assert card is not None
    event = parser.parse_event_card(card)
    assert event is not None
    assert event.name == "Rock Night"
    assert event.url == "https://live.mts.ru/moscow/events/rock-night"
    assert event.date == "28 December, 19:00"
    assert event.place == "Main Arena"
    assert event.price == "от 2500 ₽"
    assert event.image_url == "https://cdn.mts.ru/rock.jpg"


def test_mts_get_category_urls_and_max_page() -> None:
    parser = MTSLiveParser(MTSSettingsConfig(region="moscow", use_tqdm=False))
    with patch.object(parser, "_fetch_html", return_value=CATEGORY_HTML):
        urls = parser.get_category_urls()
    assert urls == [
        "https://live.mts.ru/moscow/concert",
        "https://live.mts.ru/moscow/theatre",
    ]

    soup = BeautifulSoup(PAGINATION_HTML, "html.parser")
    assert parser._extract_max_page(soup, "https://live.mts.ru/moscow/concert") == 7
    assert parser.has_next_page(soup) is True


def test_event_storage_crud_and_deduplication(tmp_path: Path) -> None:
    db_path = tmp_path / "nested" / "events.db"
    storage = EventStorage(db_path)

    ev1 = _make_event("Concert A", "https://live.mts.ru/e/1")
    ev2 = _make_event("Concert B", "https://live.mts.ru/e/2")

    assert storage.add_event(ev1) is True
    assert storage.add_event(ev1) is False
    assert storage.is_event_exists(ev1.event_id) is True
    assert storage.add_events_batch([ev1, ev2]) == 1
    assert storage.get_event_count() == 2
    assert storage.get_event_count("moscow") == 2
    assert storage.get_existing_event_ids("moscow") == {ev1.event_id, ev2.event_id}
    assert storage.clear_old_events(days=30) == 0


def test_event_exporter_and_report_generator(tmp_path: Path) -> None:
    exporter = EventExporter(tmp_path / "exports")
    assert exporter.export_to_csv([], "moscow") is None
    assert exporter.export_to_jsonl([], "moscow") is None

    events = [_make_event()]
    results = exporter.export_all(events, "moscow", ["csv", "jsonl"])
    assert results["csv"] is not None and results["csv"].exists()
    assert results["jsonl"] is not None and results["jsonl"].exists()

    summary = ReportGenerator.generate_summary(events, "moscow")
    assert "MOSCOW" in summary
    assert "Total events: 1" in summary
    assert "Main Arena" in summary


async def test_mts_async_adapter_lifecycle() -> None:
    adapter = MTSParser({"region": "moscow", "max_categories": "1", "max_pages": "1"})
    await adapter.initialize()
    assert adapter._parser is not None

    sample_event = _make_event("Jazz Evening", "https://live.mts.ru/e/jazz")
    with (
        patch.object(
            adapter._parser,
            "get_category_urls",
            return_value=[
                "https://live.mts.ru/moscow/concert",
                "https://live.mts.ru/moscow/theatre",
            ],
        ),
        patch.object(
            adapter._parser,
            "parse_category_events",
            return_value=[sample_event],
        ),
        patch.object(
            adapter._parser,
            "get_event_details",
            return_value=(["Jazz"], "Full event description"),
        ),
    ):
        categories = await adapter.get_categories()
        assert categories == [
            {
                "name": "concert",
                "title": "concert",
                "url": "https://live.mts.ru/moscow/concert",
            }
        ]
        events = [ev async for ev in adapter.scrape_category(categories[0])]
        assert len(events) == 1
        assert events[0].title == "Jazz Evening"
        assert events[0].venue == "Main Arena"

        details = await adapter.scrape_event_details(sample_event.url)
        assert details == {"tags": ["Jazz"], "full_description": "Full event description"}

    await adapter.cleanup()
    assert adapter._parser is None
