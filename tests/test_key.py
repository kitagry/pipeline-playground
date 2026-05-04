from kart.key import derive_key, tag_object, get_tag, LineageRegistry


class TestPrimitiveHashing:
    def test_same_args_same_key(self):
        k1 = derive_key("mod.fn", "0", (1, "hello"), {})
        k2 = derive_key("mod.fn", "0", (1, "hello"), {})
        assert k1 == k2

    def test_different_args_different_key(self):
        k1 = derive_key("mod.fn", "0", (1,), {})
        k2 = derive_key("mod.fn", "0", (2,), {})
        assert k1 != k2

    def test_different_version_different_key(self):
        k1 = derive_key("mod.fn", "0", (1,), {})
        k2 = derive_key("mod.fn", "1", (1,), {})
        assert k1 != k2

    def test_different_function_different_key(self):
        k1 = derive_key("mod.fn_a", "0", (1,), {})
        k2 = derive_key("mod.fn_b", "0", (1,), {})
        assert k1 != k2

    def test_kwargs_order_independent(self):
        k1 = derive_key("mod.fn", "0", (), {"a": 1, "b": 2})
        k2 = derive_key("mod.fn", "0", (), {"b": 2, "a": 1})
        assert k1 == k2

    def test_key_is_32_hex_chars(self):
        k = derive_key("mod.fn", "0", (1,), {})
        assert len(k) == 32
        assert all(c in "0123456789abcdef" for c in k)

    def test_primitives_hash_none(self):
        k1 = derive_key("mod.fn", "0", (None,), {})
        k2 = derive_key("mod.fn", "0", (None,), {})
        assert k1 == k2

    def test_primitives_hash_bool(self):
        k1 = derive_key("mod.fn", "0", (True,), {})
        k2 = derive_key("mod.fn", "0", (False,), {})
        assert k1 != k2

    def test_primitives_hash_bytes(self):
        k = derive_key("mod.fn", "0", (b"data",), {})
        assert len(k) == 32


class TestLineageHashing:
    def test_lineage_tag_used_in_key(self):
        registry = LineageRegistry()
        obj = object()
        registry.tag(obj, "upstream-cache-key-abc")

        k1 = derive_key("mod.fn", "0", (obj,), {}, registry=registry)
        k2 = derive_key("mod.fn", "0", (obj,), {}, registry=registry)
        assert k1 == k2

    def test_lineage_differs_from_pickle_hash(self):
        # object() has no stable pickle hash; lineage tag gives a stable key
        registry = LineageRegistry()
        obj = object()
        registry.tag(obj, "my-lineage-key")

        k_lineage = derive_key("mod.fn", "0", (obj,), {}, registry=registry)
        k_no_lineage = derive_key("mod.fn", "0", (obj,), {}, registry=LineageRegistry())
        # without the tag, falls back to pickle (which may differ or be unstable)
        # but importantly the two paths produce different keys for the same logical inputs
        # when lineage tag differs from content
        assert k_lineage != k_no_lineage

    def test_different_lineage_tags_different_keys(self):
        registry = LineageRegistry()
        obj = [1, 2, 3]
        registry.tag(obj, "tag-A")

        registry2 = LineageRegistry()
        registry2.tag(obj, "tag-B")

        k1 = derive_key("mod.fn", "0", (obj,), {}, registry=registry)
        k2 = derive_key("mod.fn", "0", (obj,), {}, registry=registry2)
        assert k1 != k2

    def test_tag_and_get_roundtrip(self):
        registry = LineageRegistry()
        obj = [1, 2, 3]
        registry.tag(obj, "some-key")
        assert registry.get_tag(obj) == "some-key"

    def test_get_tag_missing_returns_none(self):
        registry = LineageRegistry()
        assert registry.get_tag(object()) is None

    def test_global_tag_object_and_get_tag(self):
        obj = {"x": 1}
        tag_object(obj, "global-key-xyz")
        assert get_tag(obj) == "global-key-xyz"

    def test_evict_removes_entry(self):
        registry = LineageRegistry()
        obj = [1, 2, 3]
        registry.tag(obj, "will-evict")
        obj_id = id(obj)
        registry._evict(obj_id)
        assert obj_id not in registry._id_map
        assert obj_id not in registry._refs

    def test_tuple_of_primitives_hashes_deterministically(self):
        k1 = derive_key("mod.fn", "0", ((1, "a", None),), {})
        k2 = derive_key("mod.fn", "0", ((1, "a", None),), {})
        assert k1 == k2

    def test_frozenset_of_primitives(self):
        k1 = derive_key("mod.fn", "0", (frozenset({1, 2}),), {})
        k2 = derive_key("mod.fn", "0", (frozenset({2, 1}),), {})
        assert k1 == k2
