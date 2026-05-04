from __future__ import annotations

from unittest.mock import MagicMock, patch, PropertyMock
import pytest
from kart.storage import GCSStorage


def _make_mock_client(bucket_name: str) -> tuple[MagicMock, MagicMock, dict[str, bytes]]:
    """Returns (client_mock, bucket_mock, fake_data_store)."""
    data: dict[str, bytes] = {}
    bucket = MagicMock()
    client = MagicMock()
    client.bucket.return_value = bucket

    def make_blob(name: str) -> MagicMock:
        blob = MagicMock()
        blob.name = name

        def download():
            if name not in data:
                from google.cloud.exceptions import NotFound
                raise NotFound(name)
            return data[name]

        blob.download_as_bytes.side_effect = download
        blob.upload_from_string.side_effect = lambda b: data.__setitem__(name, b)
        blob.exists.side_effect = lambda: name in data
        blob.delete.side_effect = lambda: data.pop(name, None)
        return blob

    bucket.blob.side_effect = make_blob

    def list_blobs(prefix=""):
        blobs = []
        for k in data:
            if k.startswith(prefix):
                b = MagicMock()
                b.name = k
                blobs.append(b)
        return iter(blobs)

    bucket.list_blobs.side_effect = list_blobs
    return client, bucket, data


class TestGCSStorage:
    def _patched(self, bucket_name: str = "test-bucket", prefix: str = ""):
        client, bucket, data = _make_mock_client(bucket_name)
        with patch("google.cloud.storage.Client", return_value=client):
            storage = GCSStorage(bucket_name, prefix=prefix)
            storage._get_client()  # force init inside patch context
        return storage, data

    def test_put_and_get(self):
        storage, data = self._patched()
        storage.put("fn/abc.pkl", b"hello")
        assert storage.get("fn/abc.pkl") == b"hello"

    def test_get_missing_returns_none(self):
        storage, _ = self._patched()
        assert storage.get("missing.pkl") is None

    def test_exists_true(self):
        storage, _ = self._patched()
        storage.put("key.pkl", b"data")
        assert storage.exists("key.pkl") is True

    def test_exists_false(self):
        storage, _ = self._patched()
        assert storage.exists("missing.pkl") is False

    def test_delete(self):
        storage, _ = self._patched()
        storage.put("key.pkl", b"data")
        storage.delete("key.pkl")
        assert storage.get("key.pkl") is None

    def test_delete_nonexistent_is_noop(self):
        storage, _ = self._patched()
        storage.delete("ghost.pkl")  # should not raise

    def test_list_all(self):
        storage, _ = self._patched()
        storage.put("a/1.pkl", b"1")
        storage.put("a/2.pkl", b"2")
        storage.put("b/3.pkl", b"3")
        assert sorted(storage.list()) == ["a/1.pkl", "a/2.pkl", "b/3.pkl"]

    def test_list_with_prefix(self):
        storage, _ = self._patched()
        storage.put("a/1.pkl", b"1")
        storage.put("a/2.pkl", b"2")
        storage.put("b/3.pkl", b"3")
        assert sorted(storage.list("a/")) == ["a/1.pkl", "a/2.pkl"]

    def test_prefix_strips_from_keys(self):
        storage, data = self._patched(prefix="myproject")
        storage.put("fn/abc.pkl", b"data")
        # internally stored with prefix
        assert "myproject/fn/abc.pkl" in data
        assert storage.get("fn/abc.pkl") == b"data"

    def test_list_with_storage_prefix(self):
        storage, _ = self._patched(prefix="proj")
        storage.put("a/1.pkl", b"1")
        storage.put("b/2.pkl", b"2")
        assert sorted(storage.list()) == ["a/1.pkl", "b/2.pkl"]
