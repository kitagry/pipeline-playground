from __future__ import annotations

import os
import uuid
from pathlib import Path
from typing import Iterable, Protocol


class Storage(Protocol):
    def get(self, key: str) -> bytes | None: ...
    def put(self, key: str, value: bytes) -> None: ...
    def exists(self, key: str) -> bool: ...
    def delete(self, key: str) -> None: ...
    def list(self, prefix: str = "") -> Iterable[str]: ...


class MemoryStorage:
    def __init__(self) -> None:
        self._data: dict[str, bytes] = {}

    def get(self, key: str) -> bytes | None:
        return self._data.get(key)

    def put(self, key: str, value: bytes) -> None:
        self._data[key] = value

    def exists(self, key: str) -> bool:
        return key in self._data

    def delete(self, key: str) -> None:
        self._data.pop(key, None)

    def list(self, prefix: str = "") -> Iterable[str]:
        return [k for k in self._data if k.startswith(prefix)]


class LocalStorage:
    def __init__(self, root: str | Path = ".kart/cache") -> None:
        self._root = Path(root)

    def _path(self, key: str) -> Path:
        return self._root / key

    def get(self, key: str) -> bytes | None:
        p = self._path(key)
        if not p.exists():
            return None
        return p.read_bytes()

    def put(self, key: str, value: bytes) -> None:
        p = self._path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.parent / f".tmp.{uuid.uuid4().hex}"
        try:
            tmp.write_bytes(value)
            os.rename(tmp, p)
        except Exception:
            tmp.unlink(missing_ok=True)
            raise

    def exists(self, key: str) -> bool:
        return self._path(key).exists()

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)

    def list(self, prefix: str = "") -> Iterable[str]:
        base = self._root
        search = base / prefix if prefix else base
        if not search.exists():
            return []
        results = []
        for p in search.rglob("*"):
            if p.is_file():
                results.append(str(p.relative_to(base)))
        return results
