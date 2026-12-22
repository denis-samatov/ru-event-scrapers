"""Selenium-based scraper for Yandex Afisha with lazy optional imports."""

from __future__ import annotations

import asyncio
import random
import time
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ..common import (
    BaseParser,
    CaptchaError,
    DependencyError,
    ParsedEvent,
    RetryConfig,
    parse_bool,
    parse_int,
    parse_optional_int,
    retry_with_backoff,
)

try:
    from selenium.common.exceptions import (
        NoSuchElementException as _SeleniumNoSuchElementException,
    )
    from selenium.common.exceptions import (
        NoSuchWindowException as _SeleniumNoSuchWindowException,
    )
    from selenium.common.exceptions import (
        WebDriverException as _SeleniumWebDriverException,
    )
    from selenium.webdriver.common.by import By as _SeleniumBy

    _BY_XPATH = _SeleniumBy.XPATH
    _BY_TAG_NAME = _SeleniumBy.TAG_NAME
    _NO_SUCH_ELEMENT_EXC: type[Exception] = _SeleniumNoSuchElementException
    _DRIVER_RETRY_EXCS: tuple[type[Exception], ...] = (
        _SeleniumNoSuchWindowException,
        _SeleniumWebDriverException,
    )
except ImportError:
    _BY_XPATH = "xpath"
    _BY_TAG_NAME = "tag name"
    _NO_SUCH_ELEMENT_EXC = LookupError
    _DRIVER_RETRY_EXCS = ()


class SeleniumAfishaParser(BaseParser):
    """Scrape Yandex Afisha categories, selections, and events using Selenium.

    Selenium and ``undetected-chromedriver`` are optional dependencies loaded
    lazily in :meth:`initialize`.
    """

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        super().__init__(config)
        self.driver: Any = None
        self.base_url = str(self.config.get("base_url") or "https://afisha.yandex.ru/moscow")
        self.user_agent = str(
            self.config.get("user_agent")
            or "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
        )
        self.headless = parse_bool(self.config.get("headless"), default=True)
        self.max_categories = parse_optional_int(self.config.get("max_categories"))
        self.parse_selections = parse_bool(self.config.get("parse_selections"), default=True)
        self.max_events_for_details = parse_int(
            self.config.get("max_events_for_details"), default=10
        )
        self.parse_event_details = parse_bool(self.config.get("parse_event_details"), default=False)

    async def initialize(self) -> None:
        """Initialize an ``undetected_chromedriver.Chrome`` WebDriver instance."""
        try:
            import undetected_chromedriver as uc
        except ImportError as exc:
            raise DependencyError(
                "Yandex Afisha parser requires optional dependencies. "
                "Install with: pip install 'ru-event-scrapers[yandex]'"
            ) from exc

        options = uc.ChromeOptions()
        options.add_argument(f"user-agent={self.user_agent}")
        options.add_argument("--window-size=1920,1080")
        options.add_argument("--lang=ru-RU")
        if self.headless:
            options.add_argument("--headless=new")
        options.add_argument("--disable-blink-features=AutomationControlled")
        options.add_argument("--no-sandbox")
        options.add_argument("--disable-dev-shm-usage")

        loop = asyncio.get_running_loop()
        self.driver = await loop.run_in_executor(
            None,
            lambda: uc.Chrome(options=options, version_main=None, use_subprocess=True),
        )
        self.driver.set_page_load_timeout(60)

    async def cleanup(self) -> None:
        """Quit the active WebDriver instance if running."""
        if self.driver is not None:
            loop = asyncio.get_running_loop()
            await loop.run_in_executor(None, self.driver.quit)
            self.driver = None

    def _driver_alive_sync(self) -> bool:
        """Return ``True`` if the browser window handle is still accessible."""
        try:
            return bool(self.driver and self.driver.window_handles)
        except Exception:
            return False

    async def _ensure_driver_ready(self) -> None:
        """Ensure the WebDriver is running, restarting it if disconnected."""
        loop = asyncio.get_running_loop()
        if not await loop.run_in_executor(None, self._driver_alive_sync):
            await self.cleanup()
            await self.initialize()

    def _check_for_captcha(self) -> bool:
        """Return ``True`` if the current page HTML contains a CAPTCHA challenge."""
        try:
            page_source = str(self.driver.page_source)
            return "Я не робот" in page_source or "SmartCaptcha" in page_source
        except Exception:
            return False

    async def _wait_for_captcha_solution(self, max_wait_seconds: int = 120) -> bool:
        """Wait for manual CAPTCHA completion, saving a screenshot for inspection."""
        if not self._check_for_captcha():
            return True
        try:
            logs_dir = Path("logs")
            logs_dir.mkdir(parents=True, exist_ok=True)
            screenshot_path = logs_dir / f"captcha_{int(time.time())}.png"
            self.driver.save_screenshot(str(screenshot_path))
        except Exception:
            pass

        start = time.time()
        while time.time() - start < max_wait_seconds:
            if not self._check_for_captcha():
                await asyncio.sleep(2)
                return True
            await asyncio.sleep(2)
        raise CaptchaError("CAPTCHA was not solved within timeout")

    async def _close_popups_async(self) -> None:
        """Attempt to dismiss modal popups on the current page."""
        try:
            await asyncio.sleep(1.0)
            close_buttons = (
                '//button[@aria-label="Закрыть"]',
                '//button[contains(text(), "Закрыть")]',
            )
            for xpath in close_buttons:
                try:
                    btn = self.driver.find_element(_BY_XPATH, xpath)
                    btn.click()
                    await asyncio.sleep(0.5)
                    break
                except _NO_SUCH_ELEMENT_EXC:
                    continue
        except Exception:
            pass

    async def _scroll_page_async(self, scrolls: int = 5) -> None:
        """Scroll incrementally to trigger lazy-loaded event cards."""
        for _ in range(scrolls):
            scroll_to = random.randint(300, 800)
            self.driver.execute_script(f"window.scrollTo(0, {scroll_to})")
            await asyncio.sleep(random.uniform(0.5, 1.5))
            self.driver.execute_script("window.scrollTo(0, document.body.scrollHeight)")
            await asyncio.sleep(random.uniform(1, 2))

    async def _navigate_with_recovery(self, url: str) -> None:
        """Navigate to ``url`` and recover once from a closed/disconnected window."""
        loop = asyncio.get_running_loop()
        if not _DRIVER_RETRY_EXCS:
            await loop.run_in_executor(None, self.driver.get, url)
            return
        try:
            await loop.run_in_executor(None, self.driver.get, url)
        except _DRIVER_RETRY_EXCS as exc:
            message = str(exc).lower()
            if "no such window" in message or "disconnected" in message:
                await self.cleanup()
                await self.initialize()
                await loop.run_in_executor(None, self.driver.get, url)
            else:
                raise

    @retry_with_backoff(config=RetryConfig(max_attempts=3, base_delay=1.0))
    async def get_categories(self) -> list[dict[str, str]]:
        """Discover Yandex Afisha event categories or fall back to standard defaults."""
        await self._ensure_driver_ready()
        await self._navigate_with_recovery(self.base_url)
        await asyncio.sleep(random.uniform(3, 5))

        if self._check_for_captcha():
            await self._wait_for_captcha_solution(180)

        await self._close_popups_async()
        categories: list[dict[str, str]] = []
        seen_names: set[str] = set()
        selectors = (
            '//a[contains(@href, "/moscow/")]',
            '//nav//a[contains(@href, "/moscow/")]',
            '//header//a[contains(@href, "/moscow/")]',
        )
        for selector in selectors:
            try:
                elements = self.driver.find_elements(_BY_XPATH, selector)
                for el in elements:
                    try:
                        href = el.get_attribute("href")
                        text = (el.text or "").strip()
                        if not href or not text:
                            continue
                        if any(
                            skip in href for skip in ("selections", "places", "media", "filters")
                        ):
                            continue
                        if "/moscow/" in href:
                            parts = href.split("/moscow/")
                            if len(parts) > 1:
                                name = parts[1].split("?")[0].strip("/")
                                if name and name not in seen_names:
                                    seen_names.add(name)
                                    categories.append({"name": name, "title": text, "url": href})
                    except Exception:
                        continue
                if len(categories) > 5:
                    break
            except Exception:
                continue

        if len(categories) < 3:
            default_categories = (
                ("cinema", "Кино"),
                ("theatre", "Театр"),
                ("concert", "Концерты"),
                ("standup", "Стендап"),
                ("exhibition", "Выставки"),
                ("kids", "Детям"),
            )
            categories = [
                {"name": name, "title": title, "url": f"{self.base_url}/{name}?source=menu"}
                for name, title in default_categories
            ]

        if self.max_categories is not None:
            categories = categories[: self.max_categories]
        return categories

    async def _get_selections(self, category_name: str) -> list[dict[str, str]]:
        """Collect curated selection links for a category."""
        selections: list[dict[str, str]] = []
        try:
            cards = self.driver.find_elements(
                _BY_XPATH,
                '//a[contains(@href, "/selections/") and '
                '(contains(@href, "moscow") or contains(@href, "/msk/"))]',
            )
            for card in cards:
                href = card.get_attribute("href")
                title = (card.text or "").strip()
                if href and title and category_name in href:
                    selections.append({"name": title, "url": href})
        except Exception:
            pass
        return selections[:6]

    async def _parse_events_from_page(self, category: str) -> AsyncIterator[ParsedEvent]:
        """Yield ``ParsedEvent`` objects parsed from cards on the current page."""
        cards = self.driver.find_elements(_BY_XPATH, '//a[contains(@href, "/event-")]')
        for el in cards:
            try:
                data = self._extract_event_data(el, category)
                if not data:
                    continue
                yield ParsedEvent(
                    title=str(data["title"]),
                    url=str(data["url"]),
                    category=category,
                    description=data.get("description"),
                    date=data.get("date"),
                    price=data.get("price"),
                    venue=data.get("venue"),
                    image=data.get("image"),
                )
            except Exception:
                continue

    def _extract_event_data(self, element: Any, category: str) -> dict[str, Any] | None:
        """Extract structured event fields from a card WebElement."""
        try:
            url = element.get_attribute("href")
            title = (element.text or "").strip()
            if not title:
                try:
                    title_el = element.find_element(
                        _BY_XPATH, './/*[self::h2 or self::h3 or contains(@class, "Title")]'
                    )
                    title = (title_el.text or "").strip()
                except Exception:
                    pass
            if not title or not url:
                return None
            if any(skip in url for skip in ("/selections/", "/places/", "/filters")):
                return None

            image_url: str | None = None
            try:
                img = element.find_element(_BY_TAG_NAME, "img")
                image_url = img.get_attribute("src")
            except Exception:
                pass

            description: str | None = None
            try:
                desc_el = element.find_element(
                    _BY_XPATH,
                    './/*[contains(@class, "description") or contains(@class, "Description")]',
                )
                description = (desc_el.text or "").strip() or None
            except Exception:
                pass

            date_text: str | None = None
            try:
                date_el = element.find_element(
                    _BY_XPATH,
                    './/*[self::time or contains(@class, "date") or contains(@class, "Date")]',
                )
                date_text = (
                    date_el.get_attribute("datetime") or date_el.text or ""
                ).strip() or None
            except Exception:
                pass

            price: str | None = None
            try:
                price_el = element.find_element(
                    _BY_XPATH, './/*[contains(@class, "price") or contains(@class, "Price")]'
                )
                price = (price_el.text or "").strip() or None
            except Exception:
                pass

            venue: str | None = None
            try:
                venue_el = element.find_element(
                    _BY_XPATH,
                    './/*[contains(@class, "venue") or contains(@class, "place") '
                    'or contains(@class, "Venue") or contains(@class, "Place")]',
                )
                venue = (venue_el.text or "").strip() or None
            except Exception:
                pass

            return {
                "title": title[:500],
                "url": url,
                "category": category,
                "description": description[:1000] if description else None,
                "date": date_text,
                "price": price,
                "venue": venue,
                "image": image_url,
                "scraped_at": datetime.now(UTC).isoformat(),
            }
        except Exception:
            return None

    async def _enrich_event(self, event: ParsedEvent) -> bool:
        """Fetch and merge detail fields into ``event``; return True if enriched."""
        try:
            details = await self.scrape_event_details(event.url)
        except Exception:
            return False
        if not details:
            return False
        event.full_title = details.get("full_title") or event.full_title
        event.full_description = details.get("full_description") or event.full_description
        event.prices = details.get("prices") or event.prices
        event.dates = details.get("dates") or event.dates
        if "has_schedule" in details:
            event.has_schedule = bool(details["has_schedule"])
        return True

    @retry_with_backoff(config=RetryConfig(max_attempts=3, base_delay=1.0))
    async def scrape_category(self, category: dict[str, str]) -> AsyncIterator[ParsedEvent]:
        """Yield ``ParsedEvent`` objects for a Yandex Afisha category and its selections."""
        await self._ensure_driver_ready()
        await self._navigate_with_recovery(str(category["url"]))
        await asyncio.sleep(random.uniform(3, 5))
        if self._check_for_captcha():
            await self._wait_for_captcha_solution(120)
        await self._close_popups_async()
        await asyncio.sleep(random.uniform(2, 4))
        await self._scroll_page_async(scrolls=3)

        details_used = 0
        async for ev in self._parse_events_from_page(category["name"]):
            if (
                self.parse_event_details
                and details_used < self.max_events_for_details
                and await self._enrich_event(ev)
            ):
                details_used += 1
            yield ev

        if self.parse_selections:
            selections = await self._get_selections(category["name"])
            for sel in selections:
                try:
                    await self._ensure_driver_ready()
                    await self._navigate_with_recovery(str(sel["url"]))
                    await asyncio.sleep(random.uniform(2, 3))
                    if self._check_for_captcha():
                        await self._wait_for_captcha_solution(90)
                    async for ev in self._parse_events_from_page(category["name"]):
                        if (
                            self.parse_event_details
                            and details_used < self.max_events_for_details
                            and await self._enrich_event(ev)
                        ):
                            details_used += 1
                        yield ev
                except Exception:
                    continue

    async def scrape_event_details(self, event_url: str) -> dict[str, Any] | None:
        """Fetch full title, description, prices, dates, and schedule presence for an event."""
        try:
            loop = asyncio.get_running_loop()
            await loop.run_in_executor(None, self.driver.get, event_url)
            await asyncio.sleep(random.uniform(2, 3))
            details: dict[str, Any] = {}
            try:
                h1 = self.driver.find_element(_BY_XPATH, "//h1")
                details["full_title"] = (h1.text or "").strip()
            except Exception:
                pass
            for selector in (
                '//div[@data-test-id="event.description"]',
                '//div[contains(@class, "Description")]//p',
                '//div[contains(@class, "description")]',
            ):
                try:
                    desc = self.driver.find_element(_BY_XPATH, selector)
                    text = (desc.text or "").strip()
                    if len(text) > 50:
                        details["full_description"] = text[:2000]
                        break
                except Exception:
                    continue
            try:
                price_elements = self.driver.find_elements(
                    _BY_XPATH, '//*[contains(@data-test-id, "price") and contains(text(), "₽")]'
                )
                if price_elements:
                    details["prices"] = [
                        p.text.strip() for p in price_elements if "₽" in (p.text or "")
                    ][:10]
            except Exception:
                pass
            try:
                schedule = self.driver.find_elements(
                    _BY_XPATH, '//*[contains(@data-test-id, "schedule")]'
                )
                if schedule:
                    details["has_schedule"] = True
            except Exception:
                pass
            try:
                time_elements = self.driver.find_elements(_BY_XPATH, "//time")
                if time_elements:
                    dates = [
                        (t.get_attribute("datetime") or t.text or "").strip()
                        for t in time_elements[:10]
                    ]
                    dates = [d for d in dates if d]
                    if dates:
                        details["dates"] = dates
            except Exception:
                pass
            return details
        except Exception:
            return None
