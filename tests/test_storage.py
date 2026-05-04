import pytest
from pathlib import Path
from kart.storage import LocalStorage, MemoryStorage


class TestMemoryStorage:
    def test_put_and_get(self):
        s = MemoryStorage()
        s.put("key1", b"hello")
        assert s.get("key1") == b"hello"

    def test_get_missing_returns_none(self):
        s = MemoryStorage()
        assert s.get("missing") is None

    def test_exists(self):
        s = MemoryStorage()
        assert not s.exists("k")
        s.put("k", b"v")
        assert s.exists("k")

    def test_delete(self):
        s = MemoryStorage()
        s.put("k", b"v")
        s.delete("k")
        assert not s.exists("k")
        assert s.get("k") is None

    def test_delete_missing_is_noop(self):
        s = MemoryStorage()
        s.delete("never_existed")  # must not raise

    def test_list_empty(self):
        s = MemoryStorage()
        assert list(s.list()) == []

    def test_list_all(self):
        s = MemoryStorage()
        s.put("a/b", b"1")
        s.put("a/c", b"2")
        s.put("d/e", b"3")
        assert sorted(s.list()) == ["a/b", "a/c", "d/e"]

    def test_list_prefix(self):
        s = MemoryStorage()
        s.put("a/b", b"1")
        s.put("a/c", b"2")
        s.put("d/e", b"3")
        assert sorted(s.list("a/")) == ["a/b", "a/c"]


class TestLocalStorage:
    def test_put_and_get(self, tmp_path):
        s = LocalStorage(tmp_path)
        s.put("subdir/key1", b"data")
        assert s.get("subdir/key1") == b"data"

    def test_get_missing_returns_none(self, tmp_path):
        s = LocalStorage(tmp_path)
        assert s.get("missing") is None

    def test_exists(self, tmp_path):
        s = LocalStorage(tmp_path)
        assert not s.exists("k")
        s.put("k", b"v")
        assert s.exists("k")

    def test_delete(self, tmp_path):
        s = LocalStorage(tmp_path)
        s.put("k", b"v")
        s.delete("k")
        assert not s.exists("k")

    def test_delete_missing_is_noop(self, tmp_path):
        s = LocalStorage(tmp_path)
        s.delete("never_existed")

    def test_list_prefix(self, tmp_path):
        s = LocalStorage(tmp_path)
        s.put("fn/a.pkl", b"1")
        s.put("fn/b.pkl", b"2")
        s.put("other/c.pkl", b"3")
        assert sorted(s.list("fn/")) == ["fn/a.pkl", "fn/b.pkl"]

    def test_atomic_write(self, tmp_path):
        # no .tmp files should remain after put
        s = LocalStorage(tmp_path)
        s.put("key", b"value")
        tmp_files = list(tmp_path.rglob("*.tmp.*"))
        assert tmp_files == []

    def test_default_root(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        s = LocalStorage()
        s.put("k", b"v")
        assert (tmp_path / ".kart" / "cache" / "k").exists()

    def test_list_nonexistent_prefix_returns_empty(self, tmp_path):
        s = LocalStorage(tmp_path)
        assert list(s.list("nonexistent/")) == []

    def test_put_cleans_tmp_on_failure(self, tmp_path, monkeypatch):
        s = LocalStorage(tmp_path)
        # os.rename を失敗させて例外パスを通す
        import os
        original_rename = os.rename
        def bad_rename(src, dst):
            raise OSError("simulated failure")
        monkeypatch.setattr(os, "rename", bad_rename)
        with pytest.raises(OSError):
            s.put("key", b"data")
        # .tmp ファイルが残っていないこと
        assert list(tmp_path.rglob(".tmp.*")) == []
