"""Selenium-based scraper for Yandex Afisha.

Lightweight port from afisha-parser, adapted to local base interfaces.
Requires: undetected-chromedriver, selenium
"""

from __future__ import annotations

import asyncio
import random
import time
from datetime import datetime
from pathlib import Path
from typing import AsyncIterator, Dict, List, Optional

import undetected_chromedriver as uc
from selenium.common.exceptions import NoSuchElementException, NoSuchWindowException, WebDriverException
from selenium.webdriver.common.by import By

from ..common import BaseParser, ParsedEvent, retry_with_backoff, RetryConfig
from ..common.exceptions import CaptchaError


class SeleniumAfishaParser(BaseParser):
    """Scrapes Yandex Afisha categories and events using Selenium."""

    def __init__(self, config: Optional[Dict] = None):
        """Initializes a new parser instance.

        Args:
            config: A dictionary containing configuration options for the parser.
        """
        super().__init__(config)
        self.driver = None
        self.base_url = str(self.config.get("base_url") or "https://afisha.yandex.ru/moscow")
        self.user_agent = self.config.get(
            "user_agent",
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
        )
        self.headless = bool(self.config.get("headless", True))
        self.max_categories = self.config.get("max_categories")
        self.parse_selections = bool(self.config.get("parse_selections", True))
        self.max_events_for_details = int(self.config.get("max_events_for_details", 10))
        self.parse_event_details = bool(self.config.get("parse_event_details", False))

    async def initialize(self) -> None:
        """Initializes the Selenium WebDriver.

        This method sets up the Chrome options and creates a new `undetected_chromedriver` instance.
        """
        options = uc.ChromeOptions()
        options.add_argument(f"user-agent={self.user_agent}")
        options.add_argument("--window-size=1920,1080")
        options.add_argument("--lang=ru-RU")
        if self.headless:
            options.add_argument("--headless=new")
        options.add_argument("--disable-blink-features=AutomationControlled")
        options.add_argument("--no-sandbox")
        options.add_argument("--disable-dev-shm-usage")
        loop = asyncio.get_event_loop()
        import ssl

        ssl._create_default_https_context = ssl._create_unverified_context
        self.driver = await loop.run_in_executor(
            None, lambda: uc.Chrome(options=options, version_main=None, use_subprocess=True)
        )
        self.driver.set_page_load_timeout(60)

    async def cleanup(self) -> None:
        """Cleans up the Selenium WebDriver.

        This method quits the driver and sets it to `None`.
        """
        if self.driver:
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(None, self.driver.quit)
            self.driver = None

    def _driver_alive_sync(self) -> bool:
        """Checks if the web driver is still alive.

        Returns:
            True if the web driver is still alive, False otherwise.
        """
        try:
            return bool(self.driver and self.driver.window_handles)
        except Exception:
            return False

    async def _ensure_driver_ready(self) -> None:
        """Ensures that the web driver is ready to be used.

        If the driver is not alive, it will be cleaned up and re-initialized.
        """
        loop = asyncio.get_event_loop()
        if not await loop.run_in_executor(None, self._driver_alive_sync):
            await self.cleanup()
            await self.initialize()

    def _check_for_captcha(self) -> bool:
        """Checks if a CAPTCHA is present on the current page.

        Returns:
            True if a CAPTCHA is present, False otherwise.
        """
        try:
            html = self.driver.page_source
            return "Я не робот" in html or "SmartCaptcha" in html
        except Exception:
            return False

    async def _wait_for_captcha_solution(self, max_wait_seconds: int = 120) -> bool:
        """Waits for a CAPTCHA to be solved.

        This method will wait for a CAPTCHA to be solved for a maximum of `max_wait_seconds`.
        It will also save a screenshot of the CAPTCHA to the `logs` directory to help with manual solving.

        Args:
            max_wait_seconds: The maximum number of seconds to wait for the CAPTCHA to be solved.

        Returns:
            True if the CAPTCHA was solved, False otherwise.

        Raises:
            CaptchaError: If the CAPTCHA was not solved within the timeout.
        """
        if not self._check_for_captcha():
            return True
        # Save a screenshot to help resolve manually (best-effort)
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
        """Closes any popups that may be present on the page.

        This method will try to find and click on any close buttons on the page.
        """
        try:
            await asyncio.sleep(1.0)
            close_buttons = [
                '//button[@aria-label="Закрыть"]',
                '//button[contains(text(), "Закрыть")]',
            ]
            for xpath in close_buttons:
                try:
                    btn = self.driver.find_element(By.XPATH, xpath)
                    btn..py click()
                    await asyncio.sleep(0.5)
                    break
                except NoSuchElementException:
                    continue
        except Exception:
            pass

    async def _scroll_page_async(self, scrolls: int = 5) -> None:
        """Scrolls the page to load more content.

        Args:
            scrolls: The number of times to scroll the page.
        """
        for _ in range(scrolls):
            scroll_to = random.randint(300, 800)
            self.driver.execute_script(f"window.scrollTo(0, {scroll_to})")
            await asyncio.sleep(random.uniform(0.5, 1.5))
            self.driver.execute_script("window.scrollTo(0, document.body.scrollHeight)")
            await asyncio.sleep(random.uniform(1, 2))

    @retry_with_backoff(config=RetryConfig(max_attempts=3, base_delay=1.0))
    async def get_categories(self) -> List[Dict]:
        """Gets the list of categories from the Yandex Afisha website.

        Returns:
            A list of dictionaries, where each dictionary represents a category.
        """
        await self._ensure_driver_ready()
        loop = asyncio.get_event_loop()
        try:
            await loop.run_in_executor(None, self.driver.get, str(self.base_url))
        except (NoSuchWindowException, WebDriverException) as e:
            if "no such window" in str(e).lower() or "disconnected" in str(e).lower():
                await self.cleanup()
                await self.initialize()
                await loop.run_in_executor(None, self.driver.get, str(self.base_url))
            else:
                raise
        await asyncio.sleep(random.uniform(3, 5))

        if self._check_for_captcha():
            await self._wait_for_captcha_solution(180)

        await self._close_popups_async()
        categories: List[Dict] = []
        # Try to discover navigation links that include "/moscow/"
        selectors = [
            '//a[contains(@href, "/moscow/")]',
            '//nav//a[contains(@href, "/moscow/")]',
            '//header//a[contains(@href, "/moscow/")]',
        ]
        for selector in selectors:
            try:
                elements = self.driver.find_elements(By.XPATH, selector)
                for el in elements:
                    try:
                        href = el.get_attribute("href")
                        text = (el.text or "").strip()
                        if not href or not text:
                            continue
                        if any(skip in href for skip in ["selections", "places", "media", "filters"]):
                            continue
                        if "/moscow/" in href:
                            parts = href.split("/moscow/")
                            if len(parts) > 1:
                                name = parts[1].split("?")[0].strip("/")
                                if name and name not in [c["name"] for c in categories]:
                                    categories.append({"name": name, "title": text, "url": href})
                    except Exception:
                        continue
                if len(categories) > 5:
                    break
            except Exception:
                continue

        if len(categories) < 3:
            default_categories = [
                ("cinema", "Кино"),
                ("theatre", "Театр"),
                ("concert", "Концерты"),
                ("standup", "Стендап"),
                ("exhibition", "Выставки"),
                ("kids", "Детям"),
            ]
            categories = [
                {"name": name, "title": title, "url": f"{self.base_url}/{name}?source=menu"}
                for name, title in default_categories
            ]

        if self.max_categories:
            categories = categories[: self.max_categories]
        return categories

    async def _get_selections(self, category_name: str) -> List[Dict[str, str]]:
        """Gets a list of selections for a given category.

        Args:
            category_name: The name of the category to get selections for.

        Returns:
            A list of dictionaries, where each dictionary represents a selection.
        """
        selections: List[Dict[str, str]] = []
        try:
            cards = self.driver.find_elements(
                By.XPATH, '//a[contains(@href, "/selections/") and (contains(@href, "moscow") or contains(@href, "/msk/"))]'
            )
            for card in cards:
                href = card.get_attribute("href")
                title = (card.text or "").strip()
                if href and title and category_name in href:
                    selections.append({"name": title, "url": href})
        except Exception:
            pass
        # Limit noisy selections
        return selections[:6]

    async def _parse_events_from_page(self, category: str) -> AsyncIterator[ParsedEvent]:
        """Parses events from the current page.

        Args:
            category: The category of the events.

        Yields:
            A `ParsedEvent` for each event found on the page.
        """
        cards = self.driver.find_elements(By.XPATH, '//a[contains(@href, "/event-")]')
        for el in cards:
            try:
                data = self._extract_event_data(el, category)
                if not data:
                    continue
                yield ParsedEvent(
                    title=data["title"],
                    url=data["url"],
                    category=category,
                    description=data.get("description"),
                    date=data.get("date"),
                    price=data.get("price"),
                    venue=data.get("venue"),
                    image=data.get("image"),
                )
            except Exception:
                continue

    def _extract_event_data(self, element, category: str) -> Optional[Dict]:
        """Extracts event data from a web element.

        Args:
            element: The web element to extract data from.
            category: The category of the event.

        Returns:
            A dictionary containing the event data, or None if the data could not be extracted.
        """
        try:
            url = element.get_attribute("href")
            title = (element.text or "").strip()
            if not title:
                try:
                    title_el = element.find_element(By.XPATH, './/*[self::h2 or self::h3 or contains(@class, "Title")]')
                    title = (title_el.text or "").strip()
                except Exception:
                    pass
            image_url = None
            try:
                img = element.find_element(By.TAG_NAME, "img")
                image_url = img.get_attribute("src")
            except Exception:
                pass
            description = None
            try:
                desc_el = element.find_element(By.XPATH, './/*[contains(@class, "description") or contains(@class, "Description")]')
                description = (desc_el.text or "").strip()
            except Exception:
                pass
            if not title or not url:
                return None
            if any(x in url for x in ["/selections/", "/places/", "/filters"]):
                return None
            date_text = None
            try:
                date_el = element.find_element(By.XPATH, './/*[self::time or contains(@class, "date") or contains(@class, "Date")]')
                date_text = (date_el.get_attribute("datetime") or date_el.text or "").strip()
            except Exception:
                pass
            price = None
            try:
                p = element.find_element(By.XPATH, './/*[contains(@class, "price") or contains(@class, "Price")]')
                price = (p.text or "").strip()
            except Exception:
                pass
            venue = None
            try:
                v = element.find_element(By.XPATH, './/*[contains(@class, "venue") or contains(@class, "place") or contains(@class, "Venue") or contains(@class, "Place")]')
                venue = (v.text or "").strip()
            except Exception:
                pass
            return {
                "title": title[:500],
                "url": url,
                "category": category,
                "description": (description or None)[:1000] if description else None,
                "date": date_text,
                "price": price,
                "venue": venue,
                "image": image_url,
                "scraped_at": datetime.utcnow(),
            }
        except Exception:
            return None

    @retry_with_backoff(config=RetryConfig(max_attempts=3, base_delay=1.0))
    async def scrape_category(self, category: Dict) -> AsyncIterator[ParsedEvent]:
        """Scrapes a single category.

        Args:
            category: A dictionary representing the category to scrape.

        Yields:
            A `ParsedEvent` for each event found in the category.
        """
        loop = asyncio.get_event_loop()
        await self._ensure_driver_ready()
        url = str(category["url"]) if isinstance(category.get("url"), str) else category["url"]
        try:
            await loop.run_in_executor(None, self.driver.get, url)
        except (NoSuchWindowException, WebDriverException) as e:
            if "no such window" in str(e).lower() or "disconnected" in str(e).lower():
                await self.cleanup()
                await self.initialize()
                await loop.run_in_executor(None, self.driver.get, url)
            else:
                raise
        await asyncio.sleep(random.uniform(3, 5))
        if self._check_for_captcha():
            await self._wait_for_captcha_solution(120)
        await self._close_popups_async()
        await asyncio.sleep(random.uniform(2, 4))
        await self._scroll_page_async(scrolls=3)

        details_used = 0
        async for ev in self._parse_events_from_page(category["name"]):
            # Optionally enrich with details for a limited number of events
            if self.parse_event_details and details_used < self.max_events_for_details:
                try:
                    details = await self.scrape_event_details(ev.url)
                    if details:
                        ev.full_title = details.get("full_title") or ev.full_title
                        ev.full_description = details.get("full_description") or ev.full_description
                        ev.prices = details.get("prices") or ev.prices
                        ev.dates = details.get("dates") or ev.dates
                        ev.has_schedule = details.get("has_schedule") if "has_schedule" in details else ev.has_schedule
                        details_used += 1
                except Exception:
                    pass
            yield ev

        if self.parse_selections:
            selections = await self._get_selections(category["name"]) or []
            for sel in selections:
                try:
                    await self._ensure_driver_ready()
                    await loop.run_in_executor(None, self.driver.get, str(sel["url"]))
                    await asyncio.sleep(random.uniform(2, 3))
                    if self._check_for_captcha():
                        await self._wait_for_captcha_solution(90)
                    async for ev in self._parse_events_from_page(category["name"]):
                        if self.parse_event_details and details_used < self.max_events_for_details:
                            try:
                                details = await self.scrape_event_details(ev.url)
                                if details:
                                    ev.full_title = details.get("full_title") or ev.full_title
                                    ev.full_description = details.get("full_description") or ev.full_description
                                    ev.prices = details.get("prices") or ev.prices
                                    ev.dates = details.get("dates") or ev.dates
                                    ev.has_schedule = details.get("has_schedule") if "has_schedule" in details else ev.has_schedule
                                    details_used += 1
                            except Exception:
                                pass
                        yield ev
                except Exception:
                    continue

    async def scrape_event_details(self, event_url: str) -> Optional[Dict]:
        """Scrapes the details of a single event.

        Args:
            event_url: The URL of the event to scrape.

        Returns:
            A dictionary containing the event details, or None if the details could not be scraped.
        """
        try:
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(None, self.driver.get, event_url)
            await asyncio.sleep(random.uniform(2, 3))
            details: Dict[str, object] = {}
            try:
                h1 = self.driver.find_element(By.XPATH, "//h1")
                details["full_title"] = (h1.text or "").strip()
            except Exception:
                pass
            try:
                for selector in [
                    '//div[@data-test-id="event.description"]',
                    '//div[contains(@class, "Description")]//p',
                    '//div[contains(@class, "description")]',
                ]:
                    try:
                        desc = self.driver.find_element(By.XPATH, selector)
                        text = (desc.text or "").strip()
                        if text and len(text) > 50:
                            details["full_description"] = text[:2000]
                            break
                    except Exception:
                        continue
            except Exception:
                pass
            try:
                price_elements = self.driver.find_elements(
                    By.XPATH, '//*[contains(@data-test-id, "price") and contains(text(), "₽")]'
                )
                if price_elements:
                    prices = [p.text.strip() for p in price_elements if "₽" in p.text]
                    details["prices"] = prices[:10]
            except Exception:
                pass
            try:
                schedule = self.driver.find_elements(By.XPATH, '//*[contains(@data-test-id, "schedule")]')
                if schedule:
                    details["has_schedule"] = True
            except Exception:
                pass
            try:
                time_elements = self.driver.find_elements(By.XPATH, "//time")
                if time_elements:
                    dates: List[str] = []
                    for t in time_elements[:10]:
                        dt = t.get_attribute("datetime")
                        txt = (t.text or "").strip()
                        if dt or txt:
                            dates.append(dt or txt)
                    if dates:
                        details["dates"] = dates
            except Exception:
                pass
            return details
        except Exception:
            return None