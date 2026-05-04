from __future__ import annotations

import hashlib
import pickle
import weakref
from typing import Any


_PRIMITIVE_TYPES = (str, int, float, bool, bytes, type(None))

# process-global lineage registry
_global_registry: LineageRegistry | None = None


def _get_global_registry() -> LineageRegistry:
    global _global_registry
    if _global_registry is None:
        _global_registry = LineageRegistry()
    return _global_registry


def tag_object(obj: Any, cache_key: str) -> None:
    _get_global_registry().tag(obj, cache_key)


def get_tag(obj: Any) -> str | None:
    return _get_global_registry().get_tag(obj)


class LineageRegistry:
    def __init__(self) -> None:
        self._id_map: dict[int, str] = {}
        # weak refs for auto-eviction; not all types support them
        self._refs: dict[int, weakref.ref] = {}  # type: ignore[type-arg]

    def _evict(self, obj_id: int) -> None:
        self._id_map.pop(obj_id, None)
        self._refs.pop(obj_id, None)

    def tag(self, obj: Any, cache_key: str) -> None:
        obj_id = id(obj)
        self._id_map[obj_id] = cache_key
        try:
            self._refs[obj_id] = weakref.ref(obj, lambda _: self._evict(obj_id))
        except TypeError:
            pass  # not weakly referenceable; entry stays for process lifetime

    def get_tag(self, obj: Any) -> str | None:
        return self._id_map.get(id(obj))


def _is_primitive(value: Any) -> bool:
    if isinstance(value, _PRIMITIVE_TYPES):
        return True
    if isinstance(value, (tuple, frozenset)):
        return all(_is_primitive(v) for v in value)
    return False


def _arg_digest(value: Any, registry: LineageRegistry) -> str:
    # primitives are always content-hashed; their id() is not stable (interning)
    if _is_primitive(value):
        return hashlib.sha256(f"primitive:{repr(value)}".encode()).hexdigest()
    tag = registry.get_tag(value)
    if tag is not None:
        return hashlib.sha256(f"lineage:{tag}".encode()).hexdigest()
    return hashlib.sha256(f"pickle:{pickle.dumps(value, protocol=5).hex()}".encode()).hexdigest()


def derive_key(
    function_id: str,
    version: str,
    args: tuple[Any, ...],
    kwargs: dict[str, Any],
    *,
    registry: LineageRegistry | None = None,
) -> str:
    if registry is None:
        registry = _get_global_registry()

    args_part = "|".join(_arg_digest(a, registry) for a in args)
    kwargs_part = "|".join(
        f"{k}={_arg_digest(v, registry)}"
        for k, v in sorted(kwargs.items())
    )

    raw = f"{function_id}\0{version}\0{args_part}\0{kwargs_part}"
    return hashlib.sha256(raw.encode()).hexdigest()[:32]
