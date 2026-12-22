"""Unified Python scraping framework for Russian event platforms.

Supported sources:
- ``telegram``: public Telegram channels via web preview pages
- ``yandex`` (alias: ``selenium``): Yandex Afisha via Selenium
- ``mts``: MTS Live via HTTP + BeautifulSoup
"""

from __future__ import annotations

import importlib
from typing import Any

from .common import BaseParser, CaptchaError, DependencyError, ParsedEvent, ParserError

__version__ = "0.2.0"

_REGISTRY: dict[str, tuple[str, str]] = {
    "telegram": ("ru_event_scrapers.telegram.parser", "TelegramChannelParser"),
    "yandex": ("ru_event_scrapers.yandex.parser", "SeleniumAfishaParser"),
    "selenium": ("ru_event_scrapers.yandex.parser", "SeleniumAfishaParser"),
    "mts": ("ru_event_scrapers.mts.adapter", "MTSParser"),
}

_LAZY_EXPORTS: dict[str, tuple[str, str]] = {
    "TelegramChannelParser": ("ru_event_scrapers.telegram.parser", "TelegramChannelParser"),
    "SeleniumAfishaParser": ("ru_event_scrapers.yandex.parser", "SeleniumAfishaParser"),
    "MTSParser": ("ru_event_scrapers.mts.adapter", "MTSParser"),
    "MTSLiveParser": ("ru_event_scrapers.mts.parser", "MTSLiveParser"),
}


def available_parsers() -> tuple[str, ...]:
    """Return canonical names of all registered parsers."""
    return ("mts", "telegram", "yandex")


def create_parser(name: str, config: dict[str, Any] | None = None) -> BaseParser:
    """Instantiate a registered parser by name without eagerly loading optional extras."""
    key = name.strip().lower()
    if key not in _REGISTRY:
        available = ", ".join(sorted(_REGISTRY))
        raise ValueError(f"Unsupported parser '{name}'. Available: {available}")
    module_name, class_name = _REGISTRY[key]
    module = importlib.import_module(module_name)
    parser_cls = getattr(module, class_name)
    parser: BaseParser = parser_cls(config=config or {})
    return parser


def __getattr__(name: str) -> Any:
    if name in _LAZY_EXPORTS:
        module_name, attr_name = _LAZY_EXPORTS[name]
        module = importlib.import_module(module_name)
        return getattr(module, attr_name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "BaseParser",
    "CaptchaError",
    "DependencyError",
    "MTSLiveParser",
    "MTSParser",
    "ParsedEvent",
    "ParserError",
    "SeleniumAfishaParser",
    "TelegramChannelParser",
    "__version__",
    "available_parsers",
    "create_parser",
]
