"""Exceptions raised by event scrapers."""


class ParserError(Exception):
    """Base error for scraper-related failures."""


class CaptchaError(ParserError):
    """Raised when a CAPTCHA challenge cannot be resolved."""


class DependencyError(ParserError):
    """Raised when an optional parser dependency is not installed."""
