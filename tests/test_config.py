import os
import pytest
from pathlib import Path
from kart.config import (
    configure,
    get_config,
    reset_config,
    find_project_root,
    load_pyproject,
)
from kart.storage import LocalStorage, MemoryStorage


class TestProjectRootDiscovery:
    def test_finds_kart_dir(self, tmp_path):
        (tmp_path / ".kart").mkdir()
        subdir = tmp_path / "a" / "b"
        subdir.mkdir(parents=True)
        assert find_project_root(subdir) == tmp_path

    def test_finds_pyproject_toml(self, tmp_path):
        (tmp_path / "pyproject.toml").write_text("[project]\nname='x'\n")
        subdir = tmp_path / "src"
        subdir.mkdir()
        assert find_project_root(subdir) == tmp_path

    def test_kart_dir_takes_precedence_over_pyproject(self, tmp_path):
        (tmp_path / "pyproject.toml").write_text("[project]\nname='x'\n")
        inner = tmp_path / "inner"
        inner.mkdir()
        (inner / ".kart").mkdir()
        assert find_project_root(inner) == inner

    def test_falls_back_to_cwd(self, tmp_path):
        empty = tmp_path / "nothing"
        empty.mkdir()
        assert find_project_root(empty) == empty


class TestLoadPyproject:
    def test_reads_tool_kart_section(self, tmp_path):
        (tmp_path / "pyproject.toml").write_text(
            '[tool.kart]\nproject = "myproj"\n'
            '[tool.kart.storage]\ntype = "local"\nroot = ".kart/cache"\n'
        )
        cfg = load_pyproject(tmp_path)
        assert cfg["project"] == "myproj"
        assert cfg["storage"]["type"] == "local"

    def test_missing_pyproject_returns_empty(self, tmp_path):
        cfg = load_pyproject(tmp_path)
        assert cfg == {}

    def test_no_tool_kart_section_returns_empty(self, tmp_path):
        (tmp_path / "pyproject.toml").write_text("[project]\nname='x'\n")
        cfg = load_pyproject(tmp_path)
        assert cfg == {}


class TestConfigure:
    def setup_method(self):
        reset_config()

    def teardown_method(self):
        reset_config()

    def test_configure_storage(self):
        storage = MemoryStorage()
        configure(storage=storage)
        cfg = get_config()
        assert cfg["storage"] is storage

    def test_configure_project(self):
        configure(project="test-project")
        cfg = get_config()
        assert cfg["project"] == "test-project"

    def test_env_var_overrides_storage_type(self, monkeypatch):
        monkeypatch.setenv("KART_STORAGE_TYPE", "local")
        monkeypatch.setenv("KART_STORAGE_URI", "/tmp/kart-test")
        reset_config()
        cfg = get_config()
        assert cfg.get("storage_type") == "local"
        assert cfg.get("storage_uri") == "/tmp/kart-test"

    def test_env_var_project(self, monkeypatch):
        monkeypatch.setenv("KART_PROJECT", "env-project")
        reset_config()
        cfg = get_config()
        assert cfg.get("project") == "env-project"

    def test_env_var_log_sink(self, monkeypatch):
        monkeypatch.setenv("KART_LOG_SINK", "/tmp/kart.log")
        reset_config()
        cfg = get_config()
        assert cfg.get("log_sink") == "/tmp/kart.log"

    def test_configure_serializers(self):
        serializers = [object()]
        configure(serializers=serializers)
        cfg = get_config()
        assert cfg["serializers"] is serializers

    def test_runtime_configure_overrides_env(self, monkeypatch):
        monkeypatch.setenv("KART_PROJECT", "env-project")
        reset_config()
        configure(project="runtime-project")
        cfg = get_config()
        assert cfg["project"] == "runtime-project"
