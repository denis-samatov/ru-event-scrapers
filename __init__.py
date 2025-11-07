"""Parsers package.

Includes Telegram channel web parser and Yandex Afisha Selenium parser.
"""

from typing import Dict, Type

from .common import BaseParser
from .telegram_parser import TelegramChannelParser
from .yandex_parser import SeleniumAfishaParser

_registry: Dict[str, Type[BaseParser]] = {
    "telegram": TelegramChannelParser,
    "selenium": SeleniumAfishaParser,
}


def create_parser(name: str, config: Dict | None = None) -> BaseParser:
    """Factory to instantiate a parser by name.

    Available names: "telegram", "selenium"
    """
    key = name.strip().lower()
    if key not in _registry:
        available = ", ".join(sorted(_registry.keys()))
        raise ValueError(f"Unsupported parser '{name}'. Available: {available}")
    return _registry[key](config=config or {})


__all__ = [
    "BaseParser",
    "TelegramChannelParser",
    "SeleniumAfishaParser",
    "create_parser",
]

