"""Lightweight exceptions used by parsers."""

class ParserError(Exception):
    """Base error for parser-related failures."""


class CaptchaError(ParserError):
    """Raised when a CAPTCHA is detected and cannot be resolved."""

