"""Lightweight exceptions used by parsers."""


class ParserError(Exception):
    """Base error for parser-related failures.

    This exception is the base for all other exceptions raised by the parsers in this module.
    It can be used to catch any exception thrown by a parser.
    """


class CaptchaError(ParserError):
    """Raised when a CAPTCHA is detected and cannot be resolved.

    This exception is raised when a parser encounters a CAPTCHA that it cannot solve.
    This can happen when the parser is blocked by the website it is trying to scrape.
    """