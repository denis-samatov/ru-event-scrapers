"""Async retry helper with exponential backoff for coroutines and async generators."""

from __future__ import annotations

import asyncio
import functools
import inspect
import random
from collections.abc import AsyncIterator, Awaitable, Callable, Coroutine
from dataclasses import dataclass
from typing import Any, ParamSpec, TypeVar, overload

P = ParamSpec("P")
T = TypeVar("T")


@dataclass(frozen=True, slots=True)
class RetryConfig:
    """Configuration for ``retry_with_backoff``.

    Attributes:
        max_attempts: Maximum number of attempts including the initial call.
        base_delay: Base delay between retries, in seconds.
        max_delay: Upper bound on delay between retries, in seconds.
        exponential_base: Multiplier applied per retry attempt.
        jitter: Whether to multiply delays by a random factor in ``[0.5, 1.0)``.
        retryable_exceptions: Exception classes that trigger a retry.
    """

    max_attempts: int = 3
    base_delay: float = 1.0
    max_delay: float = 30.0
    exponential_base: float = 2.0
    jitter: bool = True
    retryable_exceptions: tuple[type[BaseException], ...] = (Exception,)


def _compute_delay(cfg: RetryConfig, attempt: int) -> float:
    """Compute retry backoff delay in seconds for zero-based ``attempt``."""
    delay = min(cfg.base_delay * (cfg.exponential_base**attempt), cfg.max_delay)
    if cfg.jitter:
        delay *= 0.5 + random.random() * 0.5
    return delay


class _RetryDecorator:
    """Typed callable returned by ``retry_with_backoff``."""

    def __init__(self, config: RetryConfig) -> None:
        self._config = config

    @overload
    def __call__(self, func: Callable[P, AsyncIterator[T]]) -> Callable[P, AsyncIterator[T]]: ...

    @overload
    def __call__(
        self, func: Callable[P, Coroutine[Any, Any, T]]
    ) -> Callable[P, Coroutine[Any, Any, T]]: ...

    @overload
    def __call__(self, func: Callable[P, Awaitable[T]]) -> Callable[P, Coroutine[Any, Any, T]]: ...

    def __call__(
        self,
        func: Callable[P, Awaitable[T]] | Callable[P, AsyncIterator[T]],
    ) -> Callable[P, Awaitable[T]] | Callable[P, AsyncIterator[T]]:
        cfg = self._config

        if inspect.isasyncgenfunction(func):
            async_gen_func = func

            @functools.wraps(async_gen_func)
            async def async_gen_wrapper(*args: P.args, **kwargs: P.kwargs) -> AsyncIterator[T]:
                for attempt in range(cfg.max_attempts):
                    yielded = False
                    try:
                        async for item in async_gen_func(*args, **kwargs):
                            yielded = True
                            yield item
                        return
                    except cfg.retryable_exceptions:
                        if yielded or attempt >= cfg.max_attempts - 1:
                            raise
                        await asyncio.sleep(_compute_delay(cfg, attempt))

            return async_gen_wrapper

        coro_func = func

        @functools.wraps(coro_func)
        async def coro_wrapper(*args: P.args, **kwargs: P.kwargs) -> T:
            for attempt in range(cfg.max_attempts):
                try:
                    result = coro_func(*args, **kwargs)
                    assert isinstance(result, Awaitable)
                    return await result
                except cfg.retryable_exceptions:
                    if attempt >= cfg.max_attempts - 1:
                        raise
                    await asyncio.sleep(_compute_delay(cfg, attempt))
            raise RuntimeError("Retry loop terminated unexpectedly")

        return coro_wrapper


def retry_with_backoff(config: RetryConfig | None = None) -> _RetryDecorator:
    """Retry async coroutine functions or async generators with exponential backoff.

    For async generators, retries are only attempted if no items have been yielded yet;
    errors raised after the first yielded item propagate immediately to avoid duplicates.
    """
    return _RetryDecorator(config or RetryConfig())
