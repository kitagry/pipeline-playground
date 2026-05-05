from kart.serializer import PickleSerializer, JsonSerializer, SerializerRegistry


class _Foo:
    def __init__(self, x):
        self.x = x


class TestPickleSerializer:
    def test_roundtrip_primitive(self):
        s = PickleSerializer()
        assert s.decode(s.encode(42)) == 42

    def test_roundtrip_custom_class(self):
        s = PickleSerializer()
        assert s.decode(s.encode(_Foo(99))).x == 99

    def test_extension(self):
        assert PickleSerializer().extension == "pkl"

    def test_matches_anything(self):
        s = PickleSerializer()
        assert s.matches(int)
        assert s.matches(list)
        assert s.matches(dict)


class TestJsonSerializer:
    def test_roundtrip_dict(self):
        s = JsonSerializer()
        data = {"a": 1, "b": [1, 2, 3]}
        assert s.decode(s.encode(data)) == data

    def test_roundtrip_list(self):
        s = JsonSerializer()
        data = [1, "two", None, True]
        assert s.decode(s.encode(data)) == data

    def test_extension(self):
        assert JsonSerializer().extension == "json"

    def test_matches_dict(self):
        assert JsonSerializer().matches(dict)

    def test_matches_list(self):
        assert JsonSerializer().matches(list)

    def test_not_matches_custom_class(self):
        class Foo: pass
        assert not JsonSerializer().matches(Foo)

    def test_encode_produces_utf8_bytes(self):
        s = JsonSerializer()
        result = s.encode({"key": "値"})
        assert isinstance(result, bytes)
        assert "値".encode() in result


class TestSerializerRegistry:
    def test_pickle_is_fallback(self):
        reg = SerializerRegistry()
        class Foo: pass
        s = reg.find(Foo)
        assert isinstance(s, PickleSerializer)

    def test_json_dispatched_for_dict(self):
        reg = SerializerRegistry()
        s = reg.find(dict)
        assert isinstance(s, JsonSerializer)

    def test_json_dispatched_for_list(self):
        reg = SerializerRegistry()
        s = reg.find(list)
        assert isinstance(s, JsonSerializer)

    def test_no_annotation_falls_back_to_pickle(self):
        reg = SerializerRegistry()
        s = reg.find(None)
        assert isinstance(s, PickleSerializer)

    def test_later_registration_takes_precedence(self):
        reg = SerializerRegistry()

        class MySerializer:
            extension = "my"
            def encode(self, v): return b""
            def decode(self, d): return None
            def matches(self, t): return t is dict

        reg.register(MySerializer())  # type: ignore[arg-type]
        s = reg.find(dict)
        assert isinstance(s, MySerializer)
