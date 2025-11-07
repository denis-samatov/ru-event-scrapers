"""Пакет для парсинга событий с сайта МТС Live."""

from .parser import MTSLiveParser
from .models import Event, MTSSelectors
from .storage import EventStorage
from .exporters import EventExporter, ReportGenerator
from .settings import MTSSettingsConfig

__version__ = "1.1.0"
__all__ = [
    "MTSLiveParser",
    "MTSSettingsConfig",
    "MTSSelectors",
    "Event",
    "EventStorage",
    "EventExporter",
    "ReportGenerator",
]
