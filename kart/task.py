from __future__ import annotations

import functools
import time
import traceback
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
from typing import Any, Callable, TypeVar

from kart.exceptions import TaskTimeoutError
from kart.log import emit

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
        function_id = f"{func.__module__}.{func.__qualname__}"

        @functools.wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> R:
            attempts = retry + 1
            last_exc: BaseException | None = None

            args_payload = _safe_repr(args, kwargs) if log_args else None
            emit(level="info", event="start", task=function_id, args=args_payload)

            t0 = time.monotonic()
            for attempt in range(attempts):
                if attempt > 0:
                    emit(
                        level="warn",
                        event="retry",
                        task=function_id,
                        extra={"attempt": attempt, "error": str(last_exc)},
                    )
                    if retry_delay > 0:
                        time.sleep(retry_delay)
                try:
                    if timeout is not None:
                        result = _call_with_timeout(func, timeout, args, kwargs)
                    else:
                        result = func(*args, **kwargs)

                    duration_ms = round((time.monotonic() - t0) * 1000, 3)
                    result_summary = repr(result)[:120] if log_result else None
                    emit(
                        level="info",
                        event="success",
                        task=function_id,
                        duration_ms=duration_ms,
                        result_summary=result_summary,
                    )
                    return result

                except (TaskTimeoutError, Exception) as exc:
                    last_exc = exc
                    if attempt < attempts - 1:
                        continue

            duration_ms = round((time.monotonic() - t0) * 1000, 3)
            emit(
                level="error",
                event="error",
                task=function_id,
                duration_ms=duration_ms,
                error=traceback.format_exception_only(type(last_exc), last_exc)[0].strip(),
            )
            raise last_exc  # type: ignore[misc]

        return wrapper

    if fn is not None:
        return decorator(fn)
    return decorator  # type: ignore[return-value]


def _safe_repr(args: tuple, kwargs: dict) -> dict[str, Any]:
    result: dict[str, Any] = {}
    if args:
        result["args"] = [repr(a)[:80] for a in args]
    if kwargs:
        result["kwargs"] = {k: repr(v)[:80] for k, v in kwargs.items()}
    return result or None  # type: ignore[return-value]


def _call_with_timeout(func: Callable, timeout: float, args: tuple, kwargs: dict) -> Any:
    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(func, *args, **kwargs)
        try:
            return future.result(timeout=timeout)
        except FuturesTimeoutError:
            raise TaskTimeoutError(f"{func.__name__} timed out after {timeout}s")
