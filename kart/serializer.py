from __future__ import annotations

import json
import pickle
from typing import Any, Protocol


class Serializer(Protocol):
    extension: str

    def encode(self, value: Any) -> bytes: ...
    def decode(self, data: bytes) -> Any: ...
    def matches(self, type_hint: type | None) -> bool: ...


class PickleSerializer:
    extension = "pkl"

    def encode(self, value: Any) -> bytes:
        return pickle.dumps(value, protocol=pickle.HIGHEST_PROTOCOL)

    def decode(self, data: bytes) -> Any:
        return pickle.loads(data)

    def matches(self, type_hint: type | None) -> bool:
        return True


class JsonSerializer:
    extension = "json"

    def encode(self, value: Any) -> bytes:
        return json.dumps(value, ensure_ascii=False).encode("utf-8")

    def decode(self, data: bytes) -> Any:
        return json.loads(data.decode("utf-8"))

    def matches(self, type_hint: type | None) -> bool:
        return type_hint in (dict, list)


class ParquetSerializer:
    extension = "parquet"

    def encode(self, value: Any) -> bytes:
        try:
            import pyarrow.parquet as pq
            import pyarrow as pa
        except ImportError:
            raise ImportError("pyarrow is required for ParquetSerializer: pip install kart[parquet]")
        import io
        buf = io.BytesIO()
        pq.write_table(pa.Table.from_pandas(value), buf)
        return buf.getvalue()

    def decode(self, data: bytes) -> Any:
        import pyarrow.parquet as pq
        import io
        return pq.read_table(io.BytesIO(data)).to_pandas()

    def matches(self, type_hint: type | None) -> bool:
        try:
            import pandas as pd
            return type_hint is pd.DataFrame
        except ImportError:  # pragma: no cover
            return False


class SerializerRegistry:
    def __init__(self) -> None:
        # later registrations take precedence (searched in reverse)
        self._serializers: list[Serializer] = [
            PickleSerializer(),
            JsonSerializer(),
            ParquetSerializer(),
        ]

    def register(self, serializer: Serializer) -> None:
        self._serializers.append(serializer)

    def find(self, type_hint: type | None) -> Serializer:
        for s in reversed(self._serializers):
            if s.matches(type_hint):
                return s
        raise RuntimeError("no serializer matched")  # pragma: no cover
