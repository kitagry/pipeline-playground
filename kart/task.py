from __future__ import annotations

import functools
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
from typing import Any, Callable, TypeVar

from kart.exceptions import TaskTimeoutError

R = TypeVar("R")


def task(
    fn: Callable[..., R] | None = None,
    *,
    retry: int = 0,
    retry_delay: float = 0.0,
    timeout: float | None = None,
    log_args: bool = True,
    log_result: bool = False,
) -> Callable[..., R]:
    def decorator(func: Callable[..., R]) -> Callable[..., R]:
        @functools.wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> R:
            attempts = retry + 1
            last_exc: BaseException | None = None

            for attempt in range(attempts):
                if attempt > 0 and retry_delay > 0:
                    time.sleep(retry_delay)
                try:
                    if timeout is not None:
                        return _call_with_timeout(func, timeout, args, kwargs)
                    return func(*args, **kwargs)
                except (TaskTimeoutError, Exception) as exc:
                    last_exc = exc
                    if attempt < attempts - 1:
                        continue
            raise last_exc  # type: ignore[misc]

        return wrapper

    if fn is not None:
        return decorator(fn)
    return decorator  # type: ignore[return-value]


def _call_with_timeout(func: Callable, timeout: float, args: tuple, kwargs: dict) -> Any:
    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(func, *args, **kwargs)
        try:
            return future.result(timeout=timeout)
        except FuturesTimeoutError:
            raise TaskTimeoutError(f"{func.__name__} timed out after {timeout}s")
