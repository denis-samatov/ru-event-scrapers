"""Configuration dataclass for the MTS Live scraper."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True)
class MTSSettingsConfig:
    """HTTP, pagination, and retry settings for ``MTSLiveParser``."""

    base_url: str = "https://live.mts.ru"
    region: str = "moscow"
    delay: float = 1.0
    request_timeout: float = 10.0
    retry_total: int = 3
    retry_backoff_factor: float = 0.5
    max_page_cap: int = 500
    page_sleep: float = 0.5
    category_sleep: float = 2.0
    user_agent: str = "MTSLiveParser/1.1 (+https://live.mts.ru)"
    use_tqdm: bool = True
    use_cache: bool = True
