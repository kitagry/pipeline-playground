from __future__ import annotations

import os
from pathlib import Path
from typing import Any

try:
    import tomllib
except ImportError:  # pragma: no cover
    import tomllib  # type: ignore[no-redef]  # Python < 3.11


_config: dict[str, Any] = {}
_runtime_overrides: dict[str, Any] = {}


def find_project_root(start: Path) -> Path:
    current = start.resolve()
    while True:
        if (current / ".kart").exists():
            return current
        if (current / "pyproject.toml").exists():
            return current
        parent = current.parent
        if parent == current:
            break
        current = parent
    return start.resolve()


def load_pyproject(root: Path) -> dict[str, Any]:
    toml_path = root / "pyproject.toml"
    if not toml_path.exists():
        return {}
    with open(toml_path, "rb") as f:
        data = tomllib.load(f)
    return data.get("tool", {}).get("kart", {})


def _load_env() -> dict[str, Any]:
    env: dict[str, Any] = {}
    if val := os.environ.get("KART_STORAGE_TYPE"):
        env["storage_type"] = val
    if val := os.environ.get("KART_STORAGE_URI"):
        env["storage_uri"] = val
    if val := os.environ.get("KART_PROJECT"):
        env["project"] = val
    if val := os.environ.get("KART_LOG_SINK"):
        env["log_sink"] = val
    return env


def _build_config() -> dict[str, Any]:
    root = find_project_root(Path.cwd())
    cfg: dict[str, Any] = {}
    cfg.update(load_pyproject(root))
    cfg.update(_load_env())
    cfg.update(_runtime_overrides)
    return cfg


def get_config() -> dict[str, Any]:
    global _config
    if not _config:
        _config = _build_config()
    return _config


def reset_config() -> None:
    global _config, _runtime_overrides
    _config = {}
    _runtime_overrides = {}


def configure(
    *,
    storage: Any = None,
    serializers: Any = None,
    project: str | None = None,
) -> None:
    global _config
    if storage is not None:
        _runtime_overrides["storage"] = storage
    if serializers is not None:
        _runtime_overrides["serializers"] = serializers
    if project is not None:
        _runtime_overrides["project"] = project
    _config = _build_config()
