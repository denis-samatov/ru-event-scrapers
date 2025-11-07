"""
Основной модуль парсера МТС Live с использованием BeautifulSoup.
Парсит события со всех категорий сайта https://live.mts.ru/moscow
"""
import logging
import time
import json
import re
from typing import List, Optional
from urllib.parse import urljoin, urlparse, parse_qs
from dataclasses import asdict
from collections import Counter

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from bs4 import BeautifulSoup

from models import Event
from settings import MTSSettingsConfig

try:
    from tqdm.auto import tqdm
except ImportError:  
    tqdm = None  

logger = logging.getLogger(__name__)

_DIGIT_SPACE_RE = re.compile(r'(?<=\d)\s+(?=\d)')
class MTSLiveParser:
    """
    Парсер событий с сайта МТС Live.
    Использует BeautifulSoup для извлечения данных о событиях.
    """
    
    def __init__(self, config: Optional[MTSSettingsConfig] = None):
        """
        Инициализация парсера.
        
        Args:
            config: объект с настройками и гиперпараметрами парсера
        """
        self.config = config or MTSSettingsConfig()

        self.base_url = self.config.base_url.rstrip('/')
        self.region = self.config.region
        self.delay = self.config.delay
        self.page_sleep = self.config.page_sleep
        self.category_sleep = self.config.category_sleep

        self.source_url = f"{self.base_url}/{self.region}"
        self.request_timeout = self.config.request_timeout

        config_use_tqdm = getattr(self.config, "use_tqdm", True)
        self.use_tqdm = bool(config_use_tqdm and tqdm is not None)
        if config_use_tqdm and tqdm is None:
            logger.info("tqdm не установлен, прогресс-бары будут отключены.")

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
        self.session.headers.setdefault(
            "User-Agent",
            self.config.user_agent,
        )

    def _fetch_html(self, url: str) -> Optional[str]:
        """Возвращает HTML страницы или None при ошибке запроса."""
        try:
            response = self.session.get(url, timeout=self.request_timeout)
            response.raise_for_status()
            return response.text
        except requests.RequestException as exc:
            logger.error(f"Ошибка сети при обращении к {url}: {exc}")
            return None
        
    def get_category_urls(self) -> List[str]:
        """
        Получает список URL всех категорий событий из навигационного меню.
        
        Returns:
            List[str]: список абсолютных URL категорий
        """
        logger.info(f"Получение категорий с {self.source_url}")
        
        html_page = self._fetch_html(self.source_url)
        if html_page is None:
            return []

        try:
            soup = BeautifulSoup(html_page, 'html.parser')

            # Находим навигационные блоки и собираем ссылки на категории
            tabs = soup.find_all(
                'nav',
                class_='[grid-area:menu] [--navigation-padding-right:theme(container.padding.DEFAULT)] tablet:[--navigation-padding-right:0] w-[calc(100%+var(--navigation-padding-right))]'
            )
            nav_blocks = tabs or soup.find_all('nav')

            category_links = []
            for nav in nav_blocks:
                for link in nav.find_all('a', href=True):
                    href = link['href']
                    if not href or href.startswith('#'):
                        continue
                    absolute_href = urljoin(self.base_url, href)
                    if f"/{self.region}" not in absolute_href:
                        continue
                    category_links.append(absolute_href)

            # Удаляем дубликаты, сохраняя порядок
            unique_links = list(dict.fromkeys(category_links))

            if not unique_links:
                logger.warning("Не удалось найти ссылки на категории")
                return []

            logger.info(f"Найдено {len(unique_links)} категорий")
            return unique_links

        except Exception as e:
            logger.error(f"Ошибка при получении категорий: {e}")
            return []
    
    def normalize_price(self, price_text: str) -> str:
        """
        Нормализует текст цены, удаляя неразрывные пробелы.
        
        Args:
            price_text: исходный текст цены (например, 'от 1\xa0000\xa0₽')
        
        Returns:
            str: нормализованная цена (например, 'от 1000 ₽')
        """
        if not price_text:
            return price_text
        
        # Заменяем неразрывные пробелы на обычные
        normalized = price_text.replace('\xa0', ' ')
        
        # Удаляем лишние пробелы между цифрами
        # Паттерн: цифры с пробелами между ними -> цифры без пробелов
        # Находим все группы цифр с пробелами и удаляем пробелы внутри них
        normalized = _DIGIT_SPACE_RE.sub('', normalized)
        
        # Убираем лишние пробелы
        normalized = ' '.join(normalized.split())
        
        return normalized
    
    def parse_event_card(self, article_elem) -> Optional[Event]:
        """
        Парсит одну карточку события из элемента article.
        
        Args:
            article_elem: BeautifulSoup элемент article
        
        Returns:
            Event или None если произошла ошибка
        """
        try:
            # URL карточки события
            link_candidates = [
                article_elem.find('a', class_='AnnouncementPreviewImage_root__MnoOp'),
                article_elem.find('a', class_='AnnouncementPreviewContent_titleContainer__yxLjU'),
                article_elem.find('a', href=lambda href: href and not href.startswith('#')),
            ]
            event_card_link = next((link for link in link_candidates if link and link.get('href')), None)
            if not event_card_link:
                return None
            event_url = urljoin(self.base_url, event_card_link.get('href', ''))

            # Изображение
            image_elem = (
                article_elem.find('img', class_='AnnouncementPreviewImage_image__WPbIb')
                or article_elem.find('img')
            )
            image_url = None
            if image_elem:
                image_url = image_elem.get('src') or image_elem.get('data-src')

            # Цена
            price_elem = article_elem.find('div', class_='flex flex-wrap items-center gap-2 mb-1')
            price_candidates = []
            if price_elem:
                link = price_elem.find('a')
                if link:
                    price_candidates.append(link.get_text(strip=True))
                price_candidates.append(price_elem.get_text(strip=True))
            else:
                price_span = article_elem.find(lambda tag: tag.name in {'span', 'div'} and '₽' in tag.get_text())
                if price_span:
                    price_candidates.append(price_span.get_text(strip=True))
            price_raw = next((candidate for candidate in price_candidates if candidate), "Цена не указана")
            price = self.normalize_price(price_raw)

            # Название
            name_elem = article_elem.find('div', class_='AnnouncementPreviewContent_titleContainer__yxLjU')
            name_link = None
            if name_elem:
                name_link = name_elem.find('a')
            if not name_link:
                name_link = article_elem.find('a', href=lambda href: href and '/events' in href)
            name = name_link.get_text(strip=True) if name_link else "Без названия"

            # Дата
            date_elem = article_elem.find('time', class_='AnnouncementPreviewContent_dateTime__9_Avp')
            if not date_elem:
                date_elem = article_elem.find('time')
            date = date_elem.get_text(strip=True) if date_elem else "Дата не указана"

            # Место
            place_elem = article_elem.find('a', class_='Link_root__7t0eK Link_underline__6QwTK text-mts-text-link-secondary-light dark:text-mts-text-link-secondary-dark Link_mediumSize__sgSF7 AnnouncementPreviewContent_venueTitle__SY0Az')
            if not place_elem:
                place_elem = article_elem.find('a', href=lambda href: href and '/place' in href)
            place = place_elem.get_text(strip=True) if place_elem else "Место не указано"

            return Event(
                name=name,
                url=event_url,
                date=date,
                place=place,
                price=price,
                image_url=image_url,
                region=self.region,
            )
        except Exception as e:
            logger.warning(f"Ошибка при парсинге карточки: {e}")
            return None
    
    def get_event_details(self, event_url: str):
        """
        Получает детальную информацию о событии (теги и описание).
        
        Args:
            event_url: URL страницы события
        
        Returns:
            tuple: (tags, description) или (None, None) при ошибке
        """
        description_page = self._fetch_html(event_url)
        if description_page is None:
            return None, None

        try:
            soup_description = BeautifulSoup(description_page, 'html.parser')
            
            # Теги - парсим каждый тег отдельно
            tags = []
            tags_container = soup_description.select_one(
                "div[class*='AnnouncementDetailsTags_container___fE9G']"
            )
            if tags_container:
                tag_elements = tags_container.select("div[class*='AnnouncementDetailsTags_tag__Sob7B']")
                if not tag_elements:
                    tag_elements = tags_container.select("div[class*='Badge_container']")
                for tag_elem in tag_elements:
                    tag_text = tag_elem.get_text(strip=True)
                    if tag_text:
                        tags.append(tag_text)
            if tags:
                tags = list(dict.fromkeys(tags))
            
            # Описание
            description_parts = []
            description_container = None

            description_container = soup_description.select_one("div[class*='CommonDescription_descriptionContainer__5AzCR CommonDescription_short__rTlR8 CommonDescription_overflow__9O44c']")
            
            if description_container:
                desc_blocks = description_container.find_all(['p', 'li'])
                for block in desc_blocks:
                    text = block.get_text(strip=True)
                    if text:
                        description_parts.append(text)
                if not description_parts:
                    text = description_container.get_text(" ", strip=True)
                    if text:
                        description_parts.append(text)
            
            description = ' '.join(description_parts) if description_parts else None
            
            return tags, description
        except Exception as e:
            logger.warning(f"Ошибка при получении деталей события: {e}")
            return None, None
    
    def has_next_page(self, soup) -> bool:
        """Проверяет наличие следующей страницы пагинации."""
        pagination_nav = soup.find(
            "nav",
            class_="Pagination_root__M9EX0 Pagination_smallSize__BwH65 mobile:justify-between",
        )

        if not pagination_nav:
            fallback_nav = soup.select_one(
                'nav[class*="Pagination_root"], nav[aria-label*="pagination" i], nav[aria-label*="пагинац" i]'
            )
            if not fallback_nav:
                return False
            pagination_nav = fallback_nav

        links = pagination_nav.find_all('a', href=True)
        if len(links) < 2:
            return False

        return 'page=' in links[-1].get('href', '')

    def _extract_event_cards(self, soup: BeautifulSoup) -> List:
        """Возвращает список элементов article, содержащих события."""
        cards = soup.find_all('article')
        relevant_cards = []
        for card in cards:
            classes = card.get('class', [])
            class_string = ' '.join(classes) if classes else ''
            if any(keyword in class_string for keyword in ('Announcement', 'EventPreview', 'EventCard')):
                relevant_cards.append(card)
                continue
            link = card.find('a', href=lambda href: href and not href.startswith('#'))
            if link:
                relevant_cards.append(card)
        return relevant_cards

    def _get_category_slug(self, category_url: str) -> str:
        """Возвращает слаг категории по ее URL."""
        parsed = urlparse(category_url)
        parts = [part for part in parsed.path.split('/') if part]
        if parts and parts[0] == self.region:
            parts = parts[1:]
        return parts[-1] if parts else self.region

    def _extract_max_page(self, soup: BeautifulSoup, category_url: str) -> Optional[int]:
        """Определяет максимальный номер страницы из блока пагинации."""

        category_path = urlparse(category_url).path.rstrip('/') or '/'
        page_numbers: set[int] = set()

        def add_page(value: Optional[int]) -> None:
            if value is None:
                return
            try:
                page_numbers.add(int(value))
            except (TypeError, ValueError):
                pass

        def page_from_href(href: str) -> Optional[int]:
            if not href:
                return None
            absolute_href = urljoin(self.base_url, href)
            parsed = urlparse(absolute_href)
            if parsed.path.rstrip('/') != category_path:
                return None
            query = parse_qs(parsed.query)
            if 'page' in query and query['page']:
                last_value = query['page'][-1]
                try:
                    return int(last_value)
                except ValueError:
                    return None
            if not query:
                return 1
            return None

        pagination_nav = soup.find(
            "nav",
            class_="Pagination_root__M9EX0 Pagination_smallSize__BwH65 mobile:justify-between",
        )

        if pagination_nav:
            button_links = pagination_nav.find_all(
                'a',
                class_="Button_root__jcpcp [--button-width:fit-content] p-[--button-padding] button-small-size Button_ghostTheme__39Cjg hover:[&:not(:active)]:[--button-bg-color:theme(colors.mts.background.hover.light)] dark:hover:[&:not(:active)]:[--button-bg-color:theme(colors.mts.background.hover.dark)] min-w-[--button-size] typo-p3-medium-compact [&:not(:hover)]:transition-none",
                href=True,
            )

            if button_links:
                max_link = button_links[-1]
                text_value = max_link.get_text(strip=True)
                if text_value.isdigit():
                    add_page(int(text_value))
                add_page(page_from_href(max_link['href']))

            links = pagination_nav.find_all('a', href=True)
            for link in links:
                add_page(page_from_href(link['href']))

        if not page_numbers:
            # fallback: более широкий поиск навигации
            for nav in soup.select('nav[class*="Pagination_root"], nav[aria-label*="pagination" i], nav[aria-label*="пагинац" i]'):
                for link in nav.find_all('a', href=True):
                    text_value = link.get_text(strip=True)
                    if text_value.isdigit():
                        add_page(int(text_value))
                    add_page(page_from_href(link['href']))

        if not page_numbers:
            # Последний шанс: ищем только ссылки с нужным путём категории
            for link in soup.select('a[href*="?page="]'):
                href = link.get('href')
                add_page(page_from_href(href))

        return max(page_numbers) if page_numbers else None
    
    def parse_page_events(self, page_url: str) -> List[Event]:
        """
        Парсит события с одной страницы.
        
        Args:
            page_url: URL страницы для парсинга
            
        Returns:
            List[Event]: список событий на странице
        """
        category_page = self._fetch_html(page_url)
        if category_page is None:
            return []

        try:
            soup_category = BeautifulSoup(category_page, 'html.parser')

            # Находим карточки событий с учетом возможных изменений классов
            event_cards = self._extract_event_cards(soup_category)

            events = []
            for card in event_cards:
                event = self.parse_event_card(card)
                if event:
                    events.append(event)
            
            return events
            
        except Exception as e:
            logger.error(f"Ошибка при парсинге страницы {page_url}: {e}")
            return []
    
    def parse_category_events(self, category_url: str, fetch_details: bool = False, max_pages: Optional[int] = None) -> List[Event]:
        """
        Парсит все события из категории со всех страниц пагинации.
        
        Args:
            category_url: URL категории событий
            fetch_details: получать ли детальную информацию (теги и описание) для каждого события
            max_pages: максимальное количество страниц для парсинга (None = все страницы)
        
        Returns:
            List[Event]: список всех спарсенных событий
        """
        logger.info(f"Парсинг категории: {category_url}")
        
        all_events = []
        page = 1

        category_slug = self._get_category_slug(category_url)
        # Track seen event URLs for this category to detect repeats
        seen_urls = set()
        # Try to detect max page from the pagination links on the first page
        category_max_page = None
        reported_page_total = None
        pagination_unknown_logged = False
        page_progress = None

        if self.use_tqdm and tqdm:
            page_progress = tqdm(
                desc=f"Страницы «{category_slug}»",
                unit="стр.",
                leave=False,
            )

        def sync_page_progress_total() -> None:
            if not page_progress:
                return
            target_total = None
            if category_max_page is not None and max_pages:
                target_total = min(category_max_page, max_pages)
            elif category_max_page is not None:
                target_total = category_max_page
            elif max_pages:
                target_total = max_pages
            if target_total is not None and page_progress.total != target_total:
                page_progress.total = target_total
                page_progress.refresh()

        if page_progress and max_pages:
            sync_page_progress_total()

        try:
            while True:
                # Формируем URL страницы
                if page == 1:
                    page_url = category_url
                else:
                    # Добавляем параметр page к URL
                    separator = '&' if '?' in category_url else '?'
                    page_url = f"{category_url}{separator}page={page}"
                
                logger.info(f"Парсинг страницы {page}: {page_url}")
                
                # Получаем HTML страницы
                category_page = self._fetch_html(page_url)
                if category_page is None:
                    logger.warning(f"Не удалось получить страницу {page_url}, останавливаемся")
                    break

                soup_category = BeautifulSoup(category_page, 'html.parser')

                # Попытка извлечь максимум страниц из пагинации (только один раз)
                if category_max_page is None:
                    category_max_page = self._extract_max_page(soup_category, category_url)
                    if category_max_page is not None and reported_page_total != category_max_page:
                        logger.info(
                            f"Количество страниц в категории «{category_slug}»: {category_max_page}"
                        )
                        if max_pages:
                            pages_to_process = min(category_max_page, max_pages)
                            if pages_to_process < category_max_page:
                                logger.info(
                                    f"Будет обработано страниц: {pages_to_process} "
                                    f"(ограничено параметром max_pages={max_pages})"
                                )
                        reported_page_total = category_max_page
                    elif category_max_page is None and not pagination_unknown_logged:
                        logger.info(
                            f"Не удалось определить количество страниц по пагинации для "
                            f"категории «{category_slug}». Будем идти до сигнала об окончании."
                        )
                        pagination_unknown_logged = True
                if page_progress:
                    sync_page_progress_total()

                # Находим все карточки событий на странице
                event_cards = self._extract_event_cards(soup_category)

                # Если на странице нет карточек, прекращаем парсинг
                if not event_cards:
                    if page_progress:
                        sync_page_progress_total()
                        page_progress.update(1)
                    logger.info(f"На странице {page} не найдено событий. Завершение парсинга категории.")
                    break
                
                logger.info(f"Найдено карточек на странице {page}: {len(event_cards)}")
                
                # Парсим события на текущей странице
                page_events = []
                total_events_on_page = len(event_cards)
                event_iterable = event_cards
                event_progress = None
                if self.use_tqdm and tqdm:
                    event_progress = tqdm(
                        event_cards,
                        desc=f"События «{category_slug}» стр.{page}",
                        unit="соб.",
                        leave=False,
                    )
                    event_iterable = event_progress
                try:
                    for i, card in enumerate(event_iterable, 1):
                        logger.info(f"Обработка события {i}/{total_events_on_page} (страница {page})...")
                        
                        # Парсим базовую информацию
                        event = self.parse_event_card(card)
                        
                        if event:
                            # Не сохраняем категорию, если она совпадает с регионом (например, 'moscow')
                            if category_slug != self.region:
                                event.category = category_slug
                            # Получаем детальную информацию, если требуется
                            if fetch_details:
                                time.sleep(self.delay)
                                tags, description = self.get_event_details(event.url)
                                event.tags = tags
                                event.description = description
                            
                            page_events.append(event)
                            logger.info(f"✓ {event.name}")
                        else:
                            logger.warning("✗ Ошибка парсинга")
                finally:
                    if event_progress:
                        event_progress.close()
                
                # Проверяем, появились ли новые события (по URL). Если нет — значит дальше идёт повторение.
                new_urls = [e.url for e in page_events if e.url not in seen_urls]
                if not new_urls:
                    if page_progress:
                        sync_page_progress_total()
                        page_progress.update(1)
                    logger.info(f"На странице {page} не обнаружено НОВЫХ событий (все уже встречались). Остановка парсинга категории.")
                    break

                # Добавляем только новые события в общий список и в набор увиденных URL
                for e in page_events:
                    if e.url not in seen_urls:
                        all_events.append(e)
                        seen_urls.add(e.url)
                logger.info(f"Собрано {len(page_events)} событий со страницы {page}")

                if page_progress:
                    sync_page_progress_total()
                    page_progress.update(1)
                
                # Проверяем ограничение на количество страниц (параметр пользователя)
                if max_pages and page >= max_pages:
                    logger.info(f"Достигнут лимит страниц ({max_pages}). Завершение парсинга категории.")
                    break

                # Если смогли вычислить максимальный номер страницы — останавливаемся после него
                if category_max_page and page >= category_max_page:
                    logger.info(f"Достигнута последняя страница по пагинации ({category_max_page}). Завершение парсинга категории.")
                    break

                # Без явной максимальной страницы полагаемся на сигналы пагинации
                has_more_pages = self.has_next_page(soup_category)
                if not has_more_pages:
                    # Если пагинация не найдена и на странице мало карточек — вероятно конец
                    if len(event_cards) < 12:
                        logger.info(
                            f"Страница {page} содержит меньше событий чем обычно и пагинация не найдена. "
                            "Вероятно это последняя страница."
                        )
                    else:
                        logger.info("Пагинация не сигнализирует о следующей странице. Завершение категории.")
                    break

                # Инструментальная защита: общий предел страниц на случай, если сайт игнорирует параметр page
                if page >= self.config.max_page_cap:
                    logger.warning(
                        f"Достигнут внутренний лимит страниц ({self.config.max_page_cap}). "
                        "Остановка, чтобы избежать зацикливания."
                    )
                    break

                # Переходим к следующей странице
                page += 1
                
                # Небольшая задержка между страницами
                time.sleep(self.page_sleep)
            
        except Exception as e:
            logger.error(f"Ошибка при парсинге категории {category_url}: {e}")
            return all_events  # Возвращаем то, что успели спарсить
        finally:
            if page_progress:
                page_progress.close()

        logger.info(f"Всего спарсено событий из категории: {len(all_events)} ({page} страниц)")
        return all_events
    
    def parse_all_categories(self, fetch_details: bool = False, max_pages: Optional[int] = None) -> List[Event]:
        """
        Парсит все события из всех категорий региона.
        
        Args:
            fetch_details: получать ли детальную информацию для каждого события
            max_pages: максимальное количество страниц для парсинга в каждой категории (None = все страницы)
        
        Returns:
            List[Event]: список всех уникальных событий
        """
        # Получаем список категорий
        category_urls = self.get_category_urls()
        
        if not category_urls:
            logger.error("Не удалось получить категории")
            return []
        
        all_categories_events = []
        total_categories = len(category_urls)
        
        logger.info(f"Найдено {total_categories} категорий для парсинга\n")
        
        category_iterable = category_urls
        category_progress = None
        if self.use_tqdm and tqdm:
            category_progress = tqdm(
                category_urls,
                desc="Категории",
                unit="кат.",
                leave=True,
            )
            category_iterable = category_progress
        
        try:
            for i, category_url in enumerate(category_iterable, 1):
                logger.info(f"\n{'='*60}")
                logger.info(f"Категория {i}/{total_categories}: {category_url}")
                logger.info(f"{'='*60}")
                
                try:
                    category_events = self.parse_category_events(
                        category_url, 
                        fetch_details=fetch_details,
                        max_pages=max_pages
                    )
                    all_categories_events.extend(category_events)
                    
                    # Задержка между категориями
                    if i < total_categories:
                        logger.info("Ожидание перед следующей категорией...")
                        time.sleep(self.category_sleep)
                except Exception as e:
                    logger.error(f"❌ Ошибка при парсинге категории: {e}")
                    continue
        finally:
            if category_progress:
                category_progress.close()
        
        logger.info(f"\n{'='*60}")
        logger.info(f"ИТОГО собрано событий из всех категорий: {len(all_categories_events)}")
        logger.info(f"{'='*60}")
        
        # Удаляем дубликаты по URL
        unique_events = {}
        for event in all_categories_events:
            if event.url not in unique_events:
                unique_events[event.url] = event
        
        final_events = list(unique_events.values())
        
        logger.info(f"После удаления дубликатов: {len(final_events)} уникальных событий")
        logger.info(f"Удалено дубликатов: {len(all_categories_events) - len(final_events)}")
        
        return final_events
    
    def save_to_json(self, events: List[Event], filename: str = 'mts_events.json'):
        """
        Сохраняет события в JSON файл.
        
        Args:
            events: список событий для сохранения
            filename: имя выходного файла
        """
        with open(filename, 'w', encoding='utf-8') as f:
            payload = []
            for event in events:
                d = asdict(event)
                # Не сохраняем поле category, если оно None или совпадает с регионом
                if d.get('category') is None or d.get('category') == d.get('region'):
                    d.pop('category', None)
                payload.append(d)
            json.dump(payload, f, ensure_ascii=False, indent=2)
        
        logger.info(f"✓ Сохранено {len(events)} событий в {filename}")
    
    def save_to_jsonl(self, events: List[Event], filename: str = 'mts_events.jsonl'):
        """
        Сохраняет события в JSONL файл (по одному событию на строку).
        
        Args:
            events: список событий для сохранения
            filename: имя выходного файла
        """
        with open(filename, 'w', encoding='utf-8') as f:
            for event in events:
                d = asdict(event)
                if d.get('category') is None or d.get('category') == d.get('region'):
                    d.pop('category', None)
                f.write(json.dumps(d, ensure_ascii=False) + '\n')
        
        logger.info(f"✓ Сохранено {len(events)} событий в {filename}")
    
    def get_statistics(self, events: List[Event], top_n: int = 10) -> dict:
        """
        Получает статистику по собранным событиям.
        
        Args:
            events: список событий
            top_n: количество топовых мест для вывода
        
        Returns:
            dict: словарь со статистикой
        """
        places = [event.place for event in events if event.place != "Место не указано"]
        place_counts = Counter(places)
        
        stats = {
            'total_events': len(events),
            'unique_places': len(place_counts),
            'events_without_place': len([e for e in events if e.place == 'Место не указано']),
            'top_places': place_counts.most_common(top_n)
        }
        
        logger.info(f"ТОП-{top_n} популярных мест проведения:")
        logger.info("=" * 60)
        for place, count in stats['top_places']:
            logger.info(f"{count:3d} событий - {place}")
        
        logger.info(f"\n{'='*60}")
        logger.info(f"Всего уникальных мест: {stats['unique_places']}")
        logger.info(f"События без места: {stats['events_without_place']}")
        
        return stats


def main():
    """
    Основная функция для запуска парсера.
    """
    import argparse
    
    # Парсим аргументы командной строки
    arg_parser = argparse.ArgumentParser(
        description='Парсер событий МТС Live',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='''
Примеры использования:
  python parser.py                    # Быстрый парсинг без деталей
  python parser.py --with-details     # Полный парсинг с тегами и описаниями (медленно!)
  python parser.py --max-pages 2      # Ограничить до 2 страниц в каждой категории
  python parser.py --with-details --max-pages 1  # Детали только с первой страницы
        '''
    )
    arg_parser.add_argument(
        '--with-details', 
        action='store_true',
        help='Собирать теги и описания для каждого события (требует много времени!)'
    )
    arg_parser.add_argument(
        '--max-pages',
        type=int,
        default=None,
        help='Максимальное количество страниц в каждой категории (по умолчанию: все)'
    )
    arg_parser.add_argument(
        '--region',
        type=str,
        default='moscow',
        help='Регион для парсинга (по умолчанию: moscow)'
    )
    arg_parser.add_argument(
        '--delay',
        type=float,
        default=1.0,
        help='Задержка между запросами в секундах (по умолчанию: 1.0)'
    )
    
    args = arg_parser.parse_args()
    
    # Настройка логирования
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    
    logger.info("=" * 60)
    logger.info("ПАРСЕР МТС LIVE")
    logger.info("=" * 60)
    logger.info(f"Регион: {args.region}")
    logger.info(f"Сбор деталей (теги+описания): {'ДА ⚠️  (медленно!)' if args.with_details else 'НЕТ (быстро)'}")
    logger.info(f"Ограничение страниц: {args.max_pages if args.max_pages else 'нет (все страницы)'}")
    logger.info(f"Задержка между запросами: {args.delay}с")
    logger.info("=" * 60)
    
    # Создаем парсер
    config = MTSSettingsConfig(region=args.region, delay=args.delay)
    parser = MTSLiveParser(config=config)
    
    # Парсим все категории
    events = parser.parse_all_categories(
        fetch_details=args.with_details,
        max_pages=args.max_pages
    )
    
    # Формируем имена файлов
    suffix = '_detailed' if args.with_details else '_basic'
    if args.max_pages:
        suffix += f'_p{args.max_pages}'
    
    json_filename = f'mts_all_events{suffix}.json'
    jsonl_filename = f'mts_all_events{suffix}.jsonl'
    
    # Сохраняем результаты
    parser.save_to_json(events, json_filename)
    parser.save_to_jsonl(events, jsonl_filename)
    
    # Выводим статистику
    stats = parser.get_statistics(events)
    
    logger.info(f"\n✓ Парсинг завершен! Собрано {len(events)} событий")


if __name__ == '__main__':
    main()