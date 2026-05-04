import pytest
from kart.serializer import ParquetSerializer, SerializerRegistry


class TestParquetSerializer:
    def test_extension(self):
        assert ParquetSerializer().extension == "parquet"

    def test_matches_dataframe(self):
        pd = pytest.importorskip("pandas")
        assert ParquetSerializer().matches(pd.DataFrame)

    def test_not_matches_other(self):
        assert not ParquetSerializer().matches(dict)
        assert not ParquetSerializer().matches(list)

    def test_roundtrip(self):
        pd = pytest.importorskip("pandas")
        pytest.importorskip("pyarrow")
        s = ParquetSerializer()
        df = pd.DataFrame({"a": [1, 2, 3], "b": ["x", "y", "z"]})
        result = s.decode(s.encode(df))
        assert list(result["a"]) == [1, 2, 3]
        assert list(result["b"]) == ["x", "y", "z"]

    def test_missing_pyarrow_raises_clear_error(self, monkeypatch):
        import sys
        monkeypatch.setitem(sys.modules, "pyarrow", None)
        monkeypatch.setitem(sys.modules, "pyarrow.parquet", None)
        s = ParquetSerializer()
        with pytest.raises(ImportError, match="pyarrow"):
            s.encode(object())


class TestRegistryWithParquet:
    def test_dataframe_dispatches_to_parquet(self):
        pd = pytest.importorskip("pandas")
        reg = SerializerRegistry()
        s = reg.find(pd.DataFrame)
        assert isinstance(s, ParquetSerializer)

    def test_parquet_priority_over_pickle(self):
        pd = pytest.importorskip("pandas")
        reg = SerializerRegistry()
        s = reg.find(pd.DataFrame)
        from kart.serializer import PickleSerializer
        assert not isinstance(s, PickleSerializer)
