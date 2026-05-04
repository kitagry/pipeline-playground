"""config が @cached / log sink に実際に反映されることを確認"""
import pytest
from kart.config import configure, reset_config
from kart.storage import MemoryStorage
from kart.cache import cached
from kart.log import configure_sink, _get_sink
import sys


class TestCachedUsesConfiguredStorage:
    def setup_method(self):
        reset_config()

    def teardown_method(self):
        reset_config()

    def test_configure_storage_used_by_cached(self):
        storage = MemoryStorage()
        configure(storage=storage)

        @cached  # no explicit storage= → must use configured one
        def fn(x: int) -> int:
            return x * 10

        fn(42)
        # If the configured MemoryStorage was used, it has the cached result
        assert len(storage._data) == 1

    def test_local_storage_used_when_no_config(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        reset_config()

        @cached
        def fn(x: int) -> int:
            return x

        fn(5)
        # Falls back to LocalStorage → file written to .kart/cache/
        assert any(tmp_path.rglob("*.pkl"))

    def test_env_var_log_sink_applied(self, monkeypatch, tmp_path):
        log_file = tmp_path / "kart.log"
        monkeypatch.setenv("KART_LOG_SINK", str(log_file))
        reset_config()
        # configure_sink を config 経由で適用
        from kart.config import get_config
        cfg = get_config()
        if cfg.get("log_sink"):
            configure_sink(cfg["log_sink"])

        from kart.log import emit
        emit(level="info", event="start")

        sink = _get_sink()
        if sink:
            sink.flush()

        assert log_file.exists()
        assert "start" in log_file.read_text()

    def test_pyproject_storage_type_readable(self, tmp_path):
        (tmp_path / "pyproject.toml").write_text(
            '[tool.kart]\nproject = "testproj"\n'
            '[tool.kart.storage]\ntype = "local"\nroot = ".kart/cache"\n'
        )
        from kart.config import load_pyproject
        cfg = load_pyproject(tmp_path)
        assert cfg["project"] == "testproj"
        assert cfg["storage"]["type"] == "local"
