"""Minimal async retry helper with backoff."""

from __future__ import annotations

import asyncio
import random
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Optional, Tuple, Type


@dataclass
class RetryConfig:
    """Configuration for the retry decorator.

    Attributes:
        max_attempts: The maximum number of attempts to make.
        base_delay: The base delay between retries, in seconds.
        max_delay: The maximum delay between retries, in seconds.
        exponential_base: The base for the exponential backoff calculation.
        jitter: Whether to add a random jitter to the delay.
        retryable_exceptions: A tuple of exceptions that should be retried.
    """

    max_attempts: int = 3
    base_delay: float = 1.0
    max_delay: float = 30.0
    exponential_base: float = 2.0
    jitter: bool = True
    retryable_exceptions: Tuple[Type[BaseException], ...] = (Exception,)


def _compute_delay(cfg: RetryConfig, attempt: int) -> float:
    """Computes the delay for the next retry attempt.

    Args:
        cfg: The retry configuration.
        attempt: The current attempt number.

    Returns:
        The delay in seconds.
    """
    delay = min(cfg.base_delay * (cfg.exponential_base ** attempt), cfg.max_delay)
    if cfg.jitter:
        delay *= 0.5 + random.random() * 0.5
    return delay


def retry_with_backoff(
    config: Optional[RetryConfig] = None,
) -> Callable[[Callable[..., Awaitable[Any]]], Callable[..., Awaitable[Any]]]:
    """Decorator for retrying async functions with exponential backoff.

    Args:
        config: The retry configuration.

    Returns:
        A decorator that wraps an async function with retry logic.
    """

    cfg = config or RetryConfig()

    def decorator(func: Callable[..., Awaitable[Any]]) -> Callable[..., Awaitable[Any]]:
        async def wrapper(*args: Any, **kwargs: Any) -> Any:
            last_exc: Optional[BaseException] = None
            for attempt in range(cfg.max_attempts):
                try:
                    return await func(*args, **kwargs)
                except cfg.retryable_exceptions as exc:  # type: ignore[misc]
                    last_exc = exc
                    if attempt == cfg.max_attempts - 1:
                        raise
                    await asyncio.sleep(_compute_delay(cfg, attempt))
            if last_exc:
                raise last_exc
        return wrapper

    return decorator
