from __future__ import annotations

import os
import threading
import uuid
from pathlib import Path
from typing import Any, Iterable, Protocol


class Storage(Protocol):
    def get(self, key: str) -> bytes | None: ...
    def put(self, key: str, value: bytes) -> None: ...
    def exists(self, key: str) -> bool: ...
    def delete(self, key: str) -> None: ...
    def list(self, prefix: str = "") -> Iterable[str]: ...


class MemoryStorage:
    def __init__(self) -> None:
        self._data: dict[str, bytes] = {}

    def get(self, key: str) -> bytes | None:
        return self._data.get(key)

    def put(self, key: str, value: bytes) -> None:
        self._data[key] = value

    def exists(self, key: str) -> bool:
        return key in self._data

    def delete(self, key: str) -> None:
        self._data.pop(key, None)

    def list(self, prefix: str = "") -> Iterable[str]:
        return [k for k in self._data if k.startswith(prefix)]


class LocalStorage:
    def __init__(self, root: str | Path = ".kart/cache") -> None:
        self._root = Path(root)

    def _path(self, key: str) -> Path:
        return self._root / key

    def get(self, key: str) -> bytes | None:
        p = self._path(key)
        if not p.exists():
            return None
        return p.read_bytes()

    def put(self, key: str, value: bytes) -> None:
        p = self._path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.parent / f".tmp.{uuid.uuid4().hex}"
        try:
            tmp.write_bytes(value)
            os.rename(tmp, p)
        except Exception:
            tmp.unlink(missing_ok=True)
            raise

    def exists(self, key: str) -> bool:
        return self._path(key).exists()

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)

    def list(self, prefix: str = "") -> Iterable[str]:
        base = self._root
        search = base / prefix if prefix else base
        if not search.exists():
            return []
        results = []
        for p in search.rglob("*"):
            if p.is_file():
                results.append(str(p.relative_to(base)))
        return results


class S3Storage:
    def __init__(self, bucket: str, prefix: str = "", **session_kwargs: Any) -> None:
        self._bucket = bucket
        self._prefix = prefix.rstrip("/")
        self._session_kwargs = session_kwargs
        self._lock = threading.Lock()
        self._client: Any = None

    def _get_client(self) -> Any:
        with self._lock:
            if self._client is None:
                import boto3
                self._client = boto3.client("s3", **self._session_kwargs)
        return self._client

    def _s3_key(self, key: str) -> str:
        return f"{self._prefix}/{key}" if self._prefix else key

    def _strip_prefix(self, s3_key: str) -> str:
        if self._prefix:
            return s3_key[len(self._prefix) + 1:]
        return s3_key

    def get(self, key: str) -> bytes | None:
        import botocore.exceptions
        try:
            resp = self._get_client().get_object(Bucket=self._bucket, Key=self._s3_key(key))
            return resp["Body"].read()
        except botocore.exceptions.ClientError as e:
            if e.response["Error"]["Code"] in ("NoSuchKey", "404"):
                return None
            raise

    def put(self, key: str, value: bytes) -> None:
        self._get_client().put_object(Bucket=self._bucket, Key=self._s3_key(key), Body=value)

    def exists(self, key: str) -> bool:
        import botocore.exceptions
        try:
            self._get_client().head_object(Bucket=self._bucket, Key=self._s3_key(key))
            return True
        except botocore.exceptions.ClientError:
            return False

    def delete(self, key: str) -> None:
        self._get_client().delete_object(Bucket=self._bucket, Key=self._s3_key(key))

    def list(self, prefix: str = "") -> Iterable[str]:
        s3_prefix = self._s3_key(prefix) if prefix else (self._prefix + "/" if self._prefix else "")
        paginator = self._get_client().get_paginator("list_objects_v2")
        keys = []
        for page in paginator.paginate(Bucket=self._bucket, Prefix=s3_prefix):
            for obj in page.get("Contents", []):
                keys.append(self._strip_prefix(obj["Key"]))
        return keys


class GCSStorage:
    def __init__(self, bucket: str, prefix: str = "", **client_kwargs: Any) -> None:
        self._bucket_name = bucket
        self._prefix = prefix.rstrip("/")
        self._client_kwargs = client_kwargs
        self._lock = threading.Lock()
        self._gcs_client: Any = None
        self._gcs_bucket: Any = None

    def _get_client(self) -> Any:
        with self._lock:
            if self._gcs_client is None:
                from google.cloud import storage as gcs
                self._gcs_client = gcs.Client(**self._client_kwargs)
                self._gcs_bucket = self._gcs_client.bucket(self._bucket_name)
        return self._gcs_bucket

    def _blob_name(self, key: str) -> str:
        return f"{self._prefix}/{key}" if self._prefix else key

    def _strip_prefix(self, blob_name: str) -> str:
        if self._prefix:
            return blob_name[len(self._prefix) + 1:]
        return blob_name

    def get(self, key: str) -> bytes | None:
        try:
            return self._get_client().blob(self._blob_name(key)).download_as_bytes()
        except Exception as e:
            if _is_not_found(e):
                return None
            raise

    def put(self, key: str, value: bytes) -> None:
        self._get_client().blob(self._blob_name(key)).upload_from_string(value)

    def exists(self, key: str) -> bool:
        return self._get_client().blob(self._blob_name(key)).exists()

    def delete(self, key: str) -> None:
        try:
            self._get_client().blob(self._blob_name(key)).delete()
        except Exception as e:
            if _is_not_found(e):
                return
            raise

    def list(self, prefix: str = "") -> Iterable[str]:
        gcs_prefix = self._blob_name(prefix) if prefix else (self._prefix + "/" if self._prefix else "")
        blobs = self._get_client().list_blobs(prefix=gcs_prefix)
        return [self._strip_prefix(b.name) for b in blobs]


def _is_not_found(exc: Exception) -> bool:
    # Checks for google.cloud.exceptions.NotFound without requiring the import at module level
    t = type(exc)
    return t.__name__ == "NotFound" and "google" in (t.__module__ or "")
