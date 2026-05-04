from __future__ import annotations

import functools
from typing import Any, Callable, TypeVar

from kart.key import derive_key, tag_object, _get_global_registry
from kart.serializer import SerializerRegistry
from kart.storage import LocalStorage

R = TypeVar("R")

_default_registry = SerializerRegistry()


def _get_default_storage() -> LocalStorage:
    return LocalStorage()


def cached(
    fn: Callable[..., R] | None = None,
    *,
    version: str = "0",
    storage: Any = None,
    serializer: Any = None,
    profile: str | None = None,
    key: Callable[..., str] | None = None,
) -> Callable[..., R]:
    def decorator(func: Callable[..., R]) -> Callable[..., R]:
        function_id = f"{func.__module__}.{func.__qualname__}"
        hints = {}
        try:
            hints = func.__annotations__
        except AttributeError:  # pragma: no cover
            pass
        return_type = hints.get("return")

        resolved_storage = storage if storage is not None else _get_default_storage()
        resolved_serializer = serializer if serializer is not None else _default_registry.find(return_type)

        @functools.wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> R:
            registry = _get_global_registry()

            if key is not None:
                custom = key(*args, **kwargs)
                cache_key = derive_key(function_id, version, (), {"__custom__": custom})
            else:
                cache_key = derive_key(function_id, version, args, kwargs, registry=registry)

            storage_key = f"{function_id.replace('.', '/')}/{cache_key}.{resolved_serializer.extension}"

            data = resolved_storage.get(storage_key)
            if data is not None:
                result = resolved_serializer.decode(data)
                tag_object(result, cache_key)
                return result

            result = func(*args, **kwargs)
            encoded = resolved_serializer.encode(result)
            resolved_storage.put(storage_key, encoded)
            tag_object(result, cache_key)
            return result

        return wrapper

    if fn is not None:
        return decorator(fn)
    return decorator  # type: ignore[return-value]
