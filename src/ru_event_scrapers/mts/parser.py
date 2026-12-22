"""BeautifulSoup-based scraper for MTS Live (``https://live.mts.ru``)."""

from __future__ import annotations

import json
import logging
import re
import time
from collections import Counter
from dataclasses import asdict
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urljoin, urlparse

import requests
from bs4 import BeautifulSoup, Tag
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from .models import Event
from .settings import MTSSettingsConfig

try:
    from tqdm.auto import tqdm as _tqdm
except ImportError:
    _tqdm = None

logger = logging.getLogger(__name__)

_DIGIT_SPACE_RE = re.compile(r"(?<=\d)\s+(?=\d)")


def _attr_str(tag: Tag, attr: str) -> str | None:
    """Return a single string attribute value from a BeautifulSoup tag."""
    value = tag.get(attr)
    if isinstance(value, str):
        return value
    if isinstance(value, list) and value and isinstance(value[0], str):
        return value[0]
    return None


def _has_non_anchor_href(href: str | None) -> bool:
    return bool(href and not href.startswith("#"))


class MTSLiveParser:
    """Synchronous scraper for MTS Live categories, paginated listings, and event pages."""

    def __init__(self, config: MTSSettingsConfig | None = None) -> None:
        self.config = config or MTSSettingsConfig()

        self.base_url = self.config.base_url.rstrip("/")
        self.region = self.config.region
        self.delay = self.config.delay
        self.page_sleep = self.config.page_sleep
        self.category_sleep = self.config.category_sleep

        self.source_url = f"{self.base_url}/{self.region}"
        self.request_timeout = self.config.request_timeout

        config_use_tqdm = bool(getattr(self.config, "use_tqdm", True))
        self.use_tqdm = config_use_tqdm and _tqdm is not None
        if config_use_tqdm and _tqdm is None:
            logger.info("tqdm is not installed; progress bars are disabled.")

        self.session = requests.Session()
        retry_strategy = Retry(
            total=self.config.retry_total,
            status_forcelist=(429, 500, 502, 503, 504),
            allowed_methods=("HEAD", "GET", "OPTIONS"),
            backoff_factor=self.config.retry_backoff_factor,
        )
        adapter = HTTPAdapter(max_retries=retry_strategy)
        self.session.mount("https://", adapter)
        self.session.mount("http://", adapter)
        self.session.headers.setdefault("User-Agent", self.config.user_agent)

    def _fetch_html(self, url: str) -> str | None:
        """Fetch raw HTML for ``url``, returning ``None`` on request errors."""
        try:
            response = self.session.get(url, timeout=self.request_timeout)
            response.raise_for_status()
            return response.text
        except requests.RequestException as exc:
            logger.error("Network error fetching %s: %s", url, exc)
            return None

    def get_category_urls(self) -> list[str]:
        """Collect unique category URLs from the region navigation bar."""
        logger.info("Fetching categories from %s", self.source_url)
        html_page = self._fetch_html(self.source_url)
        if html_page is None:
            return []

        try:
            soup = BeautifulSoup(html_page, "html.parser")
            tabs = soup.find_all(
                "nav",
                class_="[grid-area:menu] [--navigation-padding-right:theme(container.padding.DEFAULT)] tablet:[--navigation-padding-right:0] w-[calc(100%+var(--navigation-padding-right))]",
            )
            nav_blocks = tabs or soup.find_all("nav")

            category_links: list[str] = []
            for nav in nav_blocks:
                if not isinstance(nav, Tag):
                    continue
                for link in nav.find_all("a", href=True):
                    if not isinstance(link, Tag):
                        continue
                    href = _attr_str(link, "href")
                    if not href or href.startswith("#"):
                        continue
                    absolute_href = urljoin(self.base_url, href)
                    if f"/{self.region}" not in absolute_href:
                        continue
                    category_links.append(absolute_href)

            unique_links = list(dict.fromkeys(category_links))
            if not unique_links:
                logger.warning("No category links found at %s", self.source_url)
                return []

            logger.info("Found %s categories", len(unique_links))
            return unique_links
        except Exception as exc:
            logger.error("Error extracting categories: %s", exc)
            return []

    def normalize_price(self, price_text: str) -> str:
        """Normalize a price string by replacing non-breaking spaces and compacting digits."""
        if not price_text:
            return price_text
        normalized = price_text.replace("\xa0", " ")
        normalized = _DIGIT_SPACE_RE.sub("", normalized)
        return " ".join(normalized.split())

    def parse_event_card(self, article_elem: Tag) -> Event | None:
        """Parse a single ``<article>`` event card into an ``Event`` instance."""
        try:
            link_candidates = (
                article_elem.find("a", class_="AnnouncementPreviewImage_root__MnoOp"),
                article_elem.find("a", class_="AnnouncementPreviewContent_titleContainer__yxLjU"),
                article_elem.find("a", href=_has_non_anchor_href),
            )
            event_card_link = next(
                (
                    link
                    for link in link_candidates
                    if isinstance(link, Tag) and _attr_str(link, "href")
                ),
                None,
            )
            if event_card_link is None:
                return None
            href = _attr_str(event_card_link, "href") or ""
            event_url = urljoin(self.base_url, href)

            image_elem = article_elem.find(
                "img", class_="AnnouncementPreviewImage_image__WPbIb"
            ) or article_elem.find("img")
            image_url: str | None = None
            if isinstance(image_elem, Tag):
                image_url = _attr_str(image_elem, "src") or _attr_str(image_elem, "data-src")

            price_elem = article_elem.find("div", class_="flex flex-wrap items-center gap-2 mb-1")
            price_candidates: list[str] = []
            if isinstance(price_elem, Tag):
                link = price_elem.find("a")
                if isinstance(link, Tag):
                    price_candidates.append(link.get_text(strip=True))
                price_candidates.append(price_elem.get_text(strip=True))
            else:
                price_span = article_elem.find(
                    lambda tag: isinstance(tag, Tag)
                    and tag.name in {"span", "div"}
                    and "₽" in tag.get_text()
                )
                if isinstance(price_span, Tag):
                    price_candidates.append(price_span.get_text(strip=True))
            price_raw = next((c for c in price_candidates if c), "Цена не указана")
            price = self.normalize_price(price_raw)

            name_elem = article_elem.find(
                "div", class_="AnnouncementPreviewContent_titleContainer__yxLjU"
            )
            name_link = name_elem.find("a") if isinstance(name_elem, Tag) else None
            if not isinstance(name_link, Tag):
                name_link = article_elem.find("a", href=lambda h: bool(h and "/events" in h))
            name = (
                name_link.get_text(strip=True) if isinstance(name_link, Tag) else "Без названия"
            )

            date_elem = article_elem.find(
                "time", class_="AnnouncementPreviewContent_dateTime__9_Avp"
            )
            if not isinstance(date_elem, Tag):
                date_elem = article_elem.find("time")
            date = (
                date_elem.get_text(strip=True) if isinstance(date_elem, Tag) else "Дата не указана"
            )

            place_elem = article_elem.find(
                "a",
                class_=(
                    "Link_root__7t0eK Link_underline__6QwTK "
                    "text-mts-text-link-secondary-light dark:text-mts-text-link-secondary-dark "
                    "Link_mediumSize__sgSF7 AnnouncementPreviewContent_venueTitle__SY0Az"
                ),
            )
            if not isinstance(place_elem, Tag):
                place_elem = article_elem.find("a", href=lambda h: bool(h and "/place" in h))
            place = (
                place_elem.get_text(strip=True)
                if isinstance(place_elem, Tag)
                else "Место не указано"
            )

            return Event(
                name=name,
                url=event_url,
                date=date,
                place=place,
                price=price,
                image_url=image_url,
                region=self.region,
            )
        except Exception as exc:
            logger.warning("Failed to parse event card: %s", exc)
            return None

    def get_event_details(self, event_url: str) -> tuple[list[str] | None, str | None]:
        """Fetch tags and description from an event detail page."""
        description_page = self._fetch_html(event_url)
        if description_page is None:
            return None, None

        try:
            soup_description = BeautifulSoup(description_page, "html.parser")

            tags: list[str] = []
            tags_container = soup_description.select_one(
                "div[class*='AnnouncementDetailsTags_container___fE9G']"
            )
            if tags_container:
                tag_elements = tags_container.select(
                    "div[class*='AnnouncementDetailsTags_tag__Sob7B']"
                )
                if not tag_elements:
                    tag_elements = tags_container.select("div[class*='Badge_container']")
                for tag_elem in tag_elements:
                    tag_text = tag_elem.get_text(strip=True)
                    if tag_text:
                        tags.append(tag_text)
            if tags:
                tags = list(dict.fromkeys(tags))

            description_parts: list[str] = []
            description_container = soup_description.select_one(
                "div[class*='CommonDescription_descriptionContainer__5AzCR "
                "CommonDescription_short__rTlR8 CommonDescription_overflow__9O44c']"
            )
            if description_container:
                for block in description_container.find_all(["p", "li"]):
                    text = block.get_text(strip=True)
                    if text:
                        description_parts.append(text)
                if not description_parts:
                    text = description_container.get_text(" ", strip=True)
                    if text:
                        description_parts.append(text)

            description = " ".join(description_parts) if description_parts else None
            return tags, description
        except Exception as exc:
            logger.warning("Failed to fetch event details from %s: %s", event_url, exc)
            return None, None

    def has_next_page(self, soup: BeautifulSoup) -> bool:
        """Return ``True`` if the pagination controls link to a next page."""
        pagination_nav = soup.find(
            "nav",
            class_="Pagination_root__M9EX0 Pagination_smallSize__BwH65 mobile:justify-between",
        )
        if not isinstance(pagination_nav, Tag):
            pagination_nav = soup.select_one(
                'nav[class*="Pagination_root"], '
                'nav[aria-label*="pagination" i], '
                'nav[aria-label*="пагинац" i]'
            )
        if not isinstance(pagination_nav, Tag):
            return False

        links = [lnk for lnk in pagination_nav.find_all("a", href=True) if isinstance(lnk, Tag)]
        if len(links) < 2:
            return False
        last_href = _attr_str(links[-1], "href") or ""
        return "page=" in last_href

    def _extract_event_cards(self, soup: BeautifulSoup) -> list[Tag]:
        """Return ``<article>`` elements representing event cards."""
        relevant_cards: list[Tag] = []
        for card in soup.find_all("article"):
            if not isinstance(card, Tag):
                continue
            classes = card.get("class")
            class_string = " ".join(classes) if isinstance(classes, list) else str(classes or "")
            if any(
                keyword in class_string for keyword in ("Announcement", "EventPreview", "EventCard")
            ):
                relevant_cards.append(card)
                continue
            if card.find("a", href=_has_non_anchor_href):
                relevant_cards.append(card)
        return relevant_cards

    def _get_category_slug(self, category_url: str) -> str:
        """Derive a category slug from a category URL."""
        parsed = urlparse(category_url)
        parts = [part for part in parsed.path.split("/") if part]
        if parts and parts[0] == self.region:
            parts = parts[1:]
        return parts[-1] if parts else self.region

    def _extract_max_page(self, soup: BeautifulSoup, category_url: str) -> int | None:
        """Detect the maximum page number advertised by pagination controls."""
        category_path = urlparse(category_url).path.rstrip("/") or "/"
        page_numbers: set[int] = set()

        def add_page(value: int | None) -> None:
            if value is not None:
                page_numbers.add(value)

        def page_from_href(href: str | None) -> int | None:
            if not href:
                return None
            absolute_href = urljoin(self.base_url, href)
            parsed = urlparse(absolute_href)
            if parsed.path.rstrip("/") != category_path:
                return None
            query = parse_qs(parsed.query)
            if "page" in query and query["page"]:
                try:
                    return int(query["page"][-1])
                except ValueError:
                    return None
            if not query:
                return 1
            return None

        pagination_nav = soup.find(
            "nav",
            class_="Pagination_root__M9EX0 Pagination_smallSize__BwH65 mobile:justify-between",
        )
        if isinstance(pagination_nav, Tag):
            button_links = [
                lnk
                for lnk in pagination_nav.find_all(
                    "a",
                    class_=(
                        "Button_root__jcpcp [--button-width:fit-content] p-[--button-padding] "
                        "button-small-size Button_ghostTheme__39Cjg "
                        "hover:[&:not(:active)]:[--button-bg-color:theme(colors.mts.background.hover.light)] "
                        "dark:hover:[&:not(:active)]:[--button-bg-color:theme(colors.mts.background.hover.dark)] "
                        "min-w-[--button-size] typo-p3-medium-compact [&:not(:hover)]:transition-none"
                    ),
                    href=True,
                )
                if isinstance(lnk, Tag)
            ]
            if button_links:
                max_link = button_links[-1]
                text_value = max_link.get_text(strip=True)
                if text_value.isdigit():
                    add_page(int(text_value))
                add_page(page_from_href(_attr_str(max_link, "href")))

            for link in pagination_nav.find_all("a", href=True):
                if isinstance(link, Tag):
                    add_page(page_from_href(_attr_str(link, "href")))

        if not page_numbers:
            for nav in soup.select(
                'nav[class*="Pagination_root"], '
                'nav[aria-label*="pagination" i], '
                'nav[aria-label*="пагинац" i]'
            ):
                for link in nav.find_all("a", href=True):
                    if not isinstance(link, Tag):
                        continue
                    text_value = link.get_text(strip=True)
                    if text_value.isdigit():
                        add_page(int(text_value))
                    add_page(page_from_href(_attr_str(link, "href")))

        if not page_numbers:
            for link in soup.select('a[href*="?page="]'):
                add_page(page_from_href(_attr_str(link, "href")))

        return max(page_numbers) if page_numbers else None

    def parse_page_events(self, page_url: str) -> list[Event]:
        """Parse all event cards from a single listing page URL."""
        category_page = self._fetch_html(page_url)
        if category_page is None:
            return []
        try:
            soup_category = BeautifulSoup(category_page, "html.parser")
            events: list[Event] = []
            for card in self._extract_event_cards(soup_category):
                event = self.parse_event_card(card)
                if event is not None:
                    events.append(event)
            return events
        except Exception as exc:
            logger.error("Error parsing page %s: %s", page_url, exc)
            return []

    def parse_category_events(
        self,
        category_url: str,
        fetch_details: bool = False,
        max_pages: int | None = None,
    ) -> list[Event]:
        """Crawl paginated pages of a single category URL and return unique events."""
        logger.info("Scraping category: %s", category_url)
        all_events: list[Event] = []
        page = 1
        category_slug = self._get_category_slug(category_url)
        seen_urls: set[str] = set()
        category_max_page: int | None = None
        page_progress: Any = None

        if self.use_tqdm and _tqdm is not None:
            page_progress = _tqdm(desc=f"Pages '{category_slug}'", unit="page", leave=False)

        def sync_page_progress_total() -> None:
            if page_progress is None:
                return
            if category_max_page is not None and max_pages:
                target_total: int | None = min(category_max_page, max_pages)
            elif category_max_page is not None:
                target_total = category_max_page
            elif max_pages:
                target_total = max_pages
            else:
                target_total = None
            if target_total is not None and page_progress.total != target_total:
                page_progress.total = target_total
                page_progress.refresh()

        if page_progress is not None and max_pages:
            sync_page_progress_total()

        try:
            while True:
                if page == 1:
                    page_url = category_url
                else:
                    separator = "&" if "?" in category_url else "?"
                    page_url = f"{category_url}{separator}page={page}"

                logger.info("Fetching page %s: %s", page, page_url)
                category_page = self._fetch_html(page_url)
                if category_page is None:
                    logger.warning("Failed to fetch page %s; stopping category crawl", page_url)
                    break

                soup_category = BeautifulSoup(category_page, "html.parser")
                if category_max_page is None:
                    category_max_page = self._extract_max_page(soup_category, category_url)
                sync_page_progress_total()

                event_cards = self._extract_event_cards(soup_category)
                if not event_cards:
                    if page_progress is not None:
                        page_progress.update(1)
                    break

                page_events: list[Event] = []
                event_iterable: Any = event_cards
                event_progress: Any = None
                if self.use_tqdm and _tqdm is not None:
                    event_progress = _tqdm(
                        event_cards,
                        desc=f"Events '{category_slug}' p.{page}",
                        unit="ev",
                        leave=False,
                    )
                    event_iterable = event_progress

                try:
                    for card in event_iterable:
                        event = self.parse_event_card(card)
                        if event is None:
                            continue
                        if category_slug != self.region:
                            event.category = category_slug
                        if fetch_details:
                            time.sleep(self.delay)
                            tags, description = self.get_event_details(event.url)
                            event.tags = tags
                            event.description = description
                        page_events.append(event)
                finally:
                    if event_progress is not None:
                        event_progress.close()

                new_urls = [e.url for e in page_events if e.url not in seen_urls]
                if not new_urls:
                    if page_progress is not None:
                        page_progress.update(1)
                    break

                for event in page_events:
                    if event.url not in seen_urls:
                        all_events.append(event)
                        seen_urls.add(event.url)

                if page_progress is not None:
                    page_progress.update(1)

                if max_pages and page >= max_pages:
                    break
                if category_max_page and page >= category_max_page:
                    break
                if not self.has_next_page(soup_category):
                    break
                if page >= self.config.max_page_cap:
                    logger.warning("Reached max_page_cap (%s); stopping", self.config.max_page_cap)
                    break

                page += 1
                time.sleep(self.page_sleep)
        except Exception as exc:
            logger.error("Error scraping category %s: %s", category_url, exc)
            return all_events
        finally:
            if page_progress is not None:
                page_progress.close()

        logger.info("Collected %s events from %s (%s pages)", len(all_events), category_slug, page)
        return all_events

    def parse_all_categories(
        self, fetch_details: bool = False, max_pages: int | None = None
    ) -> list[Event]:
        """Crawl every category in the configured region and deduplicate events by URL."""
        category_urls = self.get_category_urls()
        if not category_urls:
            logger.error("No categories discovered for %s", self.source_url)
            return []

        all_events: list[Event] = []
        total_categories = len(category_urls)
        category_iterable: Any = category_urls
        category_progress: Any = None
        if self.use_tqdm and _tqdm is not None:
            category_progress = _tqdm(category_urls, desc="Categories", unit="cat", leave=True)
            category_iterable = category_progress

        try:
            for idx, category_url in enumerate(category_iterable, 1):
                try:
                    all_events.extend(
                        self.parse_category_events(
                            category_url,
                            fetch_details=fetch_details,
                            max_pages=max_pages,
                        )
                    )
                    if idx < total_categories:
                        time.sleep(self.category_sleep)
                except Exception as exc:
                    logger.error("Error scraping category %s: %s", category_url, exc)
        finally:
            if category_progress is not None:
                category_progress.close()

        unique_events: dict[str, Event] = {}
        for event in all_events:
            unique_events.setdefault(event.url, event)
        return list(unique_events.values())

    def save_to_json(self, events: list[Event], filename: str | Path = "mts_events.json") -> None:
        """Write events to a JSON array file."""
        path = Path(filename)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload: list[dict[str, Any]] = []
        for event in events:
            record = asdict(event)
            if record.get("category") is None or record.get("category") == record.get("region"):
                record.pop("category", None)
            payload.append(record)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        logger.info("Saved %s events to %s", len(events), path)

    def save_to_jsonl(
        self, events: list[Event], filename: str | Path = "mts_events.jsonl"
    ) -> None:
        """Write events to a JSON Lines file."""
        path = Path(filename)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8") as f:
            for event in events:
                record = asdict(event)
                if record.get("category") is None or record.get("category") == record.get("region"):
                    record.pop("category", None)
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
        logger.info("Saved %s events to %s", len(events), path)

    def get_statistics(self, events: list[Event], top_n: int = 10) -> dict[str, Any]:
        """Compute aggregate statistics and top venues across ``events``."""
        places = [event.place for event in events if event.place != "Место не указано"]
        place_counts = Counter(places)
        return {
            "total_events": len(events),
            "unique_places": len(place_counts),
            "events_without_place": sum(1 for e in events if e.place == "Место не указано"),
            "top_places": place_counts.most_common(top_n),
        }
