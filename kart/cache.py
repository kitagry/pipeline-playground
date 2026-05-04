from __future__ import annotations

import functools
import time
from typing import Any, Callable, Concatenate, Literal, ParamSpec, Protocol, TypeVar, cast, overload

from kart.key import derive_key, tag_object, _get_global_registry
from kart.log import emit
from kart.serializer import SerializerRegistry
from kart.storage import LocalStorage

R = TypeVar("R")
_T = TypeVar("_T")
_T_co = TypeVar("_T_co", covariant=True)
_R_co = TypeVar("_R_co", covariant=True)
_P = ParamSpec("_P")


class CachedCallable(Protocol[_T_co, _R_co]):
    """Protocol for functions decorated with @cached."""
    __kart_cached__: Literal[True]

    def __call__(self, *args: Any, **kwargs: Any) -> _R_co: ...


_default_registry = SerializerRegistry()


def _get_default_storage() -> Any:
    from kart.config import get_config
    cfg = get_config()
    if "storage" in cfg:
        return cfg["storage"]
    return LocalStorage()


@overload
def cached(
    fn: Callable[Concatenate[_T, _P], R],
    *,
    version: str = ...,
    storage: Any = ...,
    serializer: Any = ...,
    profile: str | None = ...,
    key: Callable[..., str] | None = ...,
) -> CachedCallable[_T, R]: ...

@overload
def cached(
    fn: Callable[..., R],
    *,
    version: str = ...,
    storage: Any = ...,
    serializer: Any = ...,
    profile: str | None = ...,
    key: Callable[..., str] | None = ...,
) -> CachedCallable[Any, R]: ...

@overload
def cached(
    fn: None = None,
    *,
    version: str = ...,
    storage: Any = ...,
    serializer: Any = ...,
    profile: str | None = ...,
    key: Callable[..., str] | None = ...,
) -> Callable[[Callable[Concatenate[_T, _P], R]], CachedCallable[_T, R]]: ...

def cached(
    fn: Callable[..., R] | None = None,
    *,
    version: str = "0",
    storage: Any = None,
    serializer: Any = None,
    profile: str | None = None,
    key: Callable[..., str] | None = None,
) -> Any:
    def decorator(func: Callable[..., R]) -> CachedCallable[Any, R]:
        function_id = f"{func.__module__}.{func.__qualname__}"
        hints = {}
        try:
            hints = func.__annotations__
        except AttributeError:  # pragma: no cover
            pass
        return_type = hints.get("return")

        resolved_storage = storage if storage is not None else _get_default_storage()
        resolved_serializer = serializer if serializer is not None else _default_registry.find(return_type)

        func.__kart_cached__ = True  # type: ignore[attr-defined]

        @functools.wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> R:
            registry = _get_global_registry()

            if key is not None:
                custom = key(*args, **kwargs)
                cache_key = derive_key(function_id, version, (), {"__custom__": custom})
            else:
                cache_key = derive_key(function_id, version, args, kwargs, registry=registry)

            storage_key = f"{function_id.replace('.', '/')}/{cache_key}.{resolved_serializer.extension}"

            t0 = time.monotonic()
            data = resolved_storage.get(storage_key)
            if data is not None:
                result = resolved_serializer.decode(data)
                tag_object(result, cache_key)
                emit(
                    level="info",
                    event="cache_hit",
                    task=function_id,
                    cache_key=cache_key,
                    duration_ms=round((time.monotonic() - t0) * 1000, 3),
                )
                return result

            emit(level="info", event="cache_miss", task=function_id, cache_key=cache_key)
            t1 = time.monotonic()
            result = func(*args, **kwargs)
            encoded = resolved_serializer.encode(result)
            resolved_storage.put(storage_key, encoded)
            tag_object(result, cache_key)
            emit(
                level="info",
                event="cache_write",
                task=function_id,
                cache_key=cache_key,
                duration_ms=round((time.monotonic() - t1) * 1000, 3),
            )
            return result

        wrapper.__kart_cached__ = True  # type: ignore[attr-defined]
        return cast("CachedCallable[Any, Any]", wrapper)

    if fn is not None:
        return decorator(fn)
    return decorator  # type: ignore[return-value]
