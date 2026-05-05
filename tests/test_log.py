import json
import logging
import sys
from kart.log import emit, configure_sink, _get_logger


class TestLogEmit:
    def test_emit_writes_json_line(self, capsys):
        configure_sink("stderr")
        emit(level="info", event="start", task="mod.fn")
        captured = capsys.readouterr()
        obj = json.loads(captured.err.strip())
        assert obj["level"] == "info"
        assert obj["event"] == "start"
        assert obj["task"] == "mod.fn"
        assert "ts" in obj

    def test_emit_null_sink_discards(self, capsys):
        configure_sink("null")
        emit(level="info", event="start")
        captured = capsys.readouterr()
        assert captured.err == ""

    def test_emit_to_file(self, tmp_path):
        log_file = tmp_path / "kart.log"
        configure_sink(str(log_file))
        emit(level="info", event="cache_hit", cache_key="abc123", duration_ms=5)
        lines = log_file.read_text().strip().splitlines()
        assert len(lines) == 1
        obj = json.loads(lines[0])
        assert obj["event"] == "cache_hit"
        assert obj["cache_key"] == "abc123"
        assert obj["duration_ms"] == 5

    def test_emit_appends_to_file(self, tmp_path):
        log_file = tmp_path / "kart.log"
        configure_sink(str(log_file))
        emit(level="info", event="start")
        emit(level="info", event="success")
        lines = log_file.read_text().strip().splitlines()
        assert len(lines) == 2

    def test_emit_omits_none_fields(self, capsys):
        configure_sink("stderr")
        emit(level="info", event="start", task=None, duration_ms=None)
        captured = capsys.readouterr()
        obj = json.loads(captured.err.strip())
        assert "task" not in obj
        assert "duration_ms" not in obj

    def test_emit_extra_kwargs(self, capsys):
        configure_sink("stderr")
        emit(level="warn", event="retry", extra={"attempt": 2})
        captured = capsys.readouterr()
        obj = json.loads(captured.err.strip())
        assert obj["extra"] == {"attempt": 2}

    def test_emit_args_and_result_and_error(self, capsys):
        configure_sink("stderr")
        emit(
            level="error",
            event="error",
            args={"x": 1},
            result_summary="short",
            error="ValueError: oops",
        )
        captured = capsys.readouterr()
        obj = json.loads(captured.err.strip())
        assert obj["args"] == {"x": 1}
        assert obj["result_summary"] == "short"
        assert obj["error"] == "ValueError: oops"

    def test_ts_is_iso8601(self, capsys):
        configure_sink("stderr")
        emit(level="info", event="start")
        captured = capsys.readouterr()
        obj = json.loads(captured.err.strip())
        from datetime import datetime
        datetime.fromisoformat(obj["ts"].replace("Z", "+00:00"))

    def test_warn_level_string(self, capsys):
        configure_sink("stderr")
        emit(level="warn", event="retry")
        captured = capsys.readouterr()
        obj = json.loads(captured.err.strip())
        assert obj["level"] == "warn"  # not "warning"


class TestSinkConfigure:
    def test_stderr_sink(self):
        configure_sink("stderr")
        logger = _get_logger()
        assert any(isinstance(h, logging.StreamHandler) for h in logger.handlers)

    def test_null_sink(self):
        configure_sink("null")
        logger = _get_logger()
        assert any(isinstance(h, logging.NullHandler) for h in logger.handlers)

    def test_file_sink(self, tmp_path):
        log_file = tmp_path / "test.log"
        configure_sink(str(log_file))
        emit(level="info", event="test_event")
        assert log_file.exists()
        obj = json.loads(log_file.read_text().strip())
        assert obj["event"] == "test_event"
