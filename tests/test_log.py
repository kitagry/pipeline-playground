import json
import sys
import io
from pathlib import Path
from kart.log import emit, configure_sink, _get_sink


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
        # should not raise
        datetime.fromisoformat(obj["ts"].replace("Z", "+00:00"))


class TestSinkConfigure:
    def test_stderr_sink(self):
        configure_sink("stderr")
        # _get_sink() returns sys.stderr dynamically
        assert _get_sink() is sys.stderr

    def test_null_sink(self):
        configure_sink("null")
        assert _get_sink() is None

    def test_file_sink(self, tmp_path):
        log_file = tmp_path / "test.log"
        configure_sink(str(log_file))
        sink = _get_sink()
        assert sink is not None
        sink.write("hello\n")
        sink.flush()
        assert log_file.read_text() == "hello\n"
