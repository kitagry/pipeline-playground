from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from typing import Any, IO

# "stderr", "null", or a file path
_sink_type: str = "stderr"
_file_handle: IO[str] | None = None


def configure_sink(sink: str) -> None:
    global _sink_type, _file_handle
    if _file_handle is not None:
        _file_handle.close()
        _file_handle = None

    if sink in ("stderr", "null"):
        _sink_type = sink
    else:
        _file_handle = open(sink, "a", encoding="utf-8")
        _sink_type = "file"


def _get_sink() -> IO[str] | None:
    if _sink_type == "null":
        return None
    if _sink_type == "file":
        return _file_handle
    return sys.stderr  # always look up dynamically so capsys/redirection works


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
    _sink = _get_sink()
    if _sink is None:
        return

    record: dict[str, Any] = {
        "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z",
        "level": level,
        "event": event,
    }
    if task is not None:
        record["task"] = task
    if duration_ms is not None:
        record["duration_ms"] = duration_ms
    if args is not None:
        record["args"] = args
    if result_summary is not None:
        record["result_summary"] = result_summary
    if error is not None:
        record["error"] = error
    if cache_key is not None:
        record["cache_key"] = cache_key
    if extra is not None:
        record["extra"] = extra

    _sink.write(json.dumps(record, ensure_ascii=False) + "\n")
    _sink.flush()
