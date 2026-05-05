from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timezone
from typing import Any

_LEVEL_MAP = {"info": logging.INFO, "warn": logging.WARNING, "error": logging.ERROR}
_LEVEL_NAME = {logging.INFO: "info", logging.WARNING: "warn", logging.ERROR: "error"}


class _KartJSONFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        obj: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, tz=timezone.utc)
                    .strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z",
            "level": _LEVEL_NAME.get(record.levelno, record.levelname.lower()),
            "event": record.getMessage(),
        }
        for key, val in getattr(record, "kart_data", {}).items():
            if val is not None:
                obj[key] = val
        return json.dumps(obj, ensure_ascii=False)


class _StderrHandler(logging.StreamHandler):
    """Looks up sys.stderr on every emit so pytest capsys redirection works."""
    def emit(self, record: logging.LogRecord) -> None:
        self.stream = sys.stderr
        super().emit(record)


def _make_handler(sink: str) -> logging.Handler:
    if sink == "stderr":
        h: logging.Handler = _StderrHandler()
    elif sink == "null":
        h = logging.NullHandler()
    else:
        h = logging.FileHandler(sink, mode="a", encoding="utf-8")
    if not isinstance(h, logging.NullHandler):
        h.setFormatter(_KartJSONFormatter())
    return h


_LOGGER = logging.getLogger("kart")
_LOGGER.propagate = False  # don't leak into root logger
_LOGGER.setLevel(logging.DEBUG)
_LOGGER.addHandler(_make_handler("stderr"))


def configure_sink(sink: str) -> None:
    for h in _LOGGER.handlers[:]:
        _LOGGER.removeHandler(h)
        h.close()
    _LOGGER.addHandler(_make_handler(sink))


def _get_logger() -> logging.Logger:
    return _LOGGER


def emit(
    *,
    level: str,
    event: str,
    task: str | None = None,
    duration_ms: int | float | None = None,
    args: dict[str, Any] | None = None,
    result_summary: str | None = None,
    error: str | None = None,
    cache_key: str | None = None,
    extra: dict[str, Any] | None = None,
) -> None:
    _LOGGER.log(
        _LEVEL_MAP.get(level, logging.INFO),
        event,
        extra={"kart_data": {
            "task": task,
            "duration_ms": duration_ms,
            "args": args,
            "result_summary": result_summary,
            "error": error,
            "cache_key": cache_key,
            "extra": extra,
        }},
    )
