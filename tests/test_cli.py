import sys
import json
import pytest
from pathlib import Path
from kart.cli import main, parse_args, run_command, cache_command, init_command


class TestParseArgs:
    def test_run_basic(self):
        args = parse_args(["run", "mymod:myfunc"])
        assert args.subcommand == "run"
        assert args.target == "mymod:myfunc"

    def test_run_with_params(self):
        args = parse_args(["run", "mymod:fn", "--x", "1", "--y", "hello"])
        assert args.params == [("x", "1"), ("y", "hello")]

    def test_cache_list(self):
        args = parse_args(["cache", "list"])
        assert args.cache_cmd == "list"

    def test_cache_invalidate(self):
        args = parse_args(["cache", "invalidate", "my_func"])
        assert args.func_name == "my_func"

    def test_cache_clear(self):
        args = parse_args(["cache", "clear", "--yes"])
        assert args.yes is True

    def test_cache_size(self):
        args = parse_args(["cache", "size"])
        assert args.cache_cmd == "size"

    def test_init(self):
        args = parse_args(["init"])
        assert args.subcommand == "init"


class TestRunCommand:
    def test_runs_simple_function(self, tmp_path):
        mod = tmp_path / "mymod.py"
        mod.write_text("def fn(x: int) -> int:\n    return x * 2\n")
        result = run_command(str(mod) + ":fn", [("x", "3")])
        assert result == 6

    def test_type_coercion_int(self, tmp_path):
        mod = tmp_path / "mymod.py"
        mod.write_text("def fn(x: int) -> int:\n    return x\n")
        result = run_command(str(mod) + ":fn", [("x", "42")])
        assert result == 42

    def test_type_coercion_float(self, tmp_path):
        mod = tmp_path / "mymod.py"
        mod.write_text("def fn(x: float) -> float:\n    return x\n")
        result = run_command(str(mod) + ":fn", [("x", "3.14")])
        assert abs(result - 3.14) < 1e-9

    def test_type_coercion_bool(self, tmp_path):
        mod = tmp_path / "mymod.py"
        mod.write_text("def fn(x: bool) -> bool:\n    return x\n")
        result = run_command(str(mod) + ":fn", [("x", "true")])
        assert result is True

    def test_module_not_found_raises(self):
        with pytest.raises(SystemExit) as exc_info:
            run_command("nonexistent_module:fn", [])
        assert exc_info.value.code == 2

    def test_function_raises_exits_1(self, tmp_path):
        mod = tmp_path / "mymod.py"
        mod.write_text("def fn() -> None:\n    raise ValueError('oops')\n")
        with pytest.raises(SystemExit) as exc_info:
            run_command(str(mod) + ":fn", [])
        assert exc_info.value.code == 1


class TestRunCommandEdgeCases:
    def test_target_without_colon_exits_2(self):
        with pytest.raises(SystemExit) as exc_info:
            run_command("no_colon_here", [])
        assert exc_info.value.code == 2

    def test_file_not_found_exits_2(self):
        with pytest.raises(SystemExit) as exc_info:
            run_command("/nonexistent/path.py:fn", [])
        assert exc_info.value.code == 2

    def test_function_not_found_exits_2(self, tmp_path):
        mod = tmp_path / "mymod.py"
        mod.write_text("x = 1\n")
        with pytest.raises(SystemExit) as exc_info:
            run_command(str(mod) + ":nonexistent_fn", [])
        assert exc_info.value.code == 2

    def test_type_coercion_list(self, tmp_path):
        mod = tmp_path / "mymod.py"
        mod.write_text("def fn(x: list) -> list:\n    return x\n")
        result = run_command(str(mod) + ":fn", [("x", "[1,2,3]")])
        assert result == [1, 2, 3]

    def test_type_coercion_dict(self, tmp_path):
        mod = tmp_path / "mymod.py"
        mod.write_text("def fn(x: dict) -> dict:\n    return x\n")
        result = run_command(str(mod) + ":fn", [("x", '{"a":1}')])
        assert result == {"a": 1}

    def test_no_annotation_passes_string(self, tmp_path):
        mod = tmp_path / "mymod.py"
        mod.write_text("def fn(x):\n    return x\n")
        result = run_command(str(mod) + ":fn", [("x", "hello")])
        assert result == "hello"

    def test_str_annotation_passes_string(self, tmp_path):
        mod = tmp_path / "mymod.py"
        mod.write_text("def fn(x: str) -> str:\n    return x\n")
        result = run_command(str(mod) + ":fn", [("x", "world")])
        assert result == "world"


class TestCacheCommand:
    def test_cache_list(self, tmp_path, capsys):
        from kart.storage import LocalStorage
        s = LocalStorage(tmp_path)
        s.put("mod/fn/abc123.pkl", b"data")
        cache_command("list", storage_root=tmp_path)
        captured = capsys.readouterr()
        assert "mod/fn/abc123.pkl" in captured.out

    def test_cache_size(self, tmp_path, capsys):
        from kart.storage import LocalStorage
        s = LocalStorage(tmp_path)
        s.put("fn/key.pkl", b"hello")
        cache_command("size", storage_root=tmp_path)
        captured = capsys.readouterr()
        assert "5" in captured.out  # 5 bytes

    def test_cache_invalidate(self, tmp_path):
        from kart.storage import LocalStorage
        s = LocalStorage(tmp_path)
        s.put("mod/fn/abc.pkl", b"x")
        s.put("mod/other/abc.pkl", b"y")
        cache_command("invalidate", func_name="fn", storage_root=tmp_path)
        assert not s.exists("mod/fn/abc.pkl")
        assert s.exists("mod/other/abc.pkl")

    def test_cache_clear(self, tmp_path):
        from kart.storage import LocalStorage
        s = LocalStorage(tmp_path)
        s.put("fn/key.pkl", b"x")
        cache_command("clear", yes=True, storage_root=tmp_path)
        assert list(s.list()) == []

    def test_cache_list_with_module_filter(self, tmp_path, capsys):
        from kart.storage import LocalStorage
        s = LocalStorage(tmp_path)
        s.put("mod/fn/abc.pkl", b"x")
        s.put("other/fn/abc.pkl", b"y")
        cache_command("list", module_name="mod", storage_root=tmp_path)
        captured = capsys.readouterr()
        assert "mod/fn/abc.pkl" in captured.out
        assert "other/fn/abc.pkl" not in captured.out

    def test_cache_list_with_func_filter(self, tmp_path, capsys):
        from kart.storage import LocalStorage
        s = LocalStorage(tmp_path)
        s.put("fn/abc.pkl", b"x")
        cache_command("list", func_name="fn", storage_root=tmp_path)
        captured = capsys.readouterr()
        assert "fn/abc.pkl" in captured.out

    def test_cache_invalidate_no_func_exits(self, tmp_path):
        with pytest.raises(SystemExit) as exc_info:
            cache_command("invalidate", func_name=None, storage_root=tmp_path)
        assert exc_info.value.code == 2

    def test_cache_clear_interactive_yes(self, tmp_path, monkeypatch):
        from kart.storage import LocalStorage
        s = LocalStorage(tmp_path)
        s.put("fn/key.pkl", b"x")
        monkeypatch.setattr("builtins.input", lambda _: "y")
        cache_command("clear", yes=False, storage_root=tmp_path)
        assert list(s.list()) == []

    def test_cache_clear_interactive_no(self, tmp_path, monkeypatch):
        from kart.storage import LocalStorage
        s = LocalStorage(tmp_path)
        s.put("fn/key.pkl", b"x")
        monkeypatch.setattr("builtins.input", lambda _: "n")
        cache_command("clear", yes=False, storage_root=tmp_path)
        assert s.exists("fn/key.pkl")  # not cleared

    def test_cache_size_by_func(self, tmp_path, capsys):
        from kart.storage import LocalStorage
        s = LocalStorage(tmp_path)
        s.put("mod/fn/key.pkl", b"hello")
        cache_command("size", by_func=True, storage_root=tmp_path)
        captured = capsys.readouterr()
        assert "fn: 5 bytes" in captured.out


class TestMain:
    def test_main_run(self, tmp_path, capsys):
        mod = tmp_path / "mymod.py"
        mod.write_text("def fn(x: int) -> int:\n    print(x)\n    return x\n")
        main(["run", str(mod) + ":fn", "--x", "7"])
        captured = capsys.readouterr()
        assert "7" in captured.out

    def test_main_init(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        main(["init"])
        assert (tmp_path / ".kart").exists()

    def test_main_cache_list(self, tmp_path, monkeypatch, capsys):
        monkeypatch.chdir(tmp_path)
        (tmp_path / ".kart" / "cache").mkdir(parents=True)
        from kart.storage import LocalStorage
        LocalStorage(tmp_path / ".kart" / "cache").put("fn/k.pkl", b"x")
        main(["cache", "list"])
        captured = capsys.readouterr()
        assert "fn/k.pkl" in captured.out

    def test_main_no_subcommand_exits(self):
        with pytest.raises(SystemExit):
            main([])


class TestInitCommand:
    def test_creates_kart_dir(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        init_command(cwd=tmp_path)
        assert (tmp_path / ".kart").exists()

    def test_appends_gitignore(self, tmp_path):
        gitignore = tmp_path / ".gitignore"
        gitignore.write_text("*.pyc\n")
        init_command(cwd=tmp_path)
        assert ".kart/" in gitignore.read_text()

    def test_does_not_duplicate_gitignore(self, tmp_path):
        gitignore = tmp_path / ".gitignore"
        gitignore.write_text(".kart/\n")
        init_command(cwd=tmp_path)
        assert gitignore.read_text().count(".kart/") == 1

    def test_adds_pyproject_skeleton(self, tmp_path):
        (tmp_path / "pyproject.toml").write_text("[project]\nname='x'\n")
        init_command(cwd=tmp_path)
        content = (tmp_path / "pyproject.toml").read_text()
        assert "[tool.kart]" in content
