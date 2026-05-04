from kart.cache import cached
from kart.storage import MemoryStorage
from kart.key import get_tag


class TestCachedDecorator:
    def test_basic_cache_hit(self):
        storage = MemoryStorage()
        call_count = 0

        @cached(storage=storage)
        def fn(x: int) -> int:
            nonlocal call_count
            call_count += 1
            return x * 2

        assert fn(3) == 6
        assert fn(3) == 6
        assert call_count == 1  # second call hits cache

    def test_cache_miss_calls_function(self):
        storage = MemoryStorage()
        call_count = 0

        @cached(storage=storage)
        def fn(x: int) -> int:
            nonlocal call_count
            call_count += 1
            return x

        fn(1)
        fn(2)
        assert call_count == 2

    def test_version_bump_invalidates_cache(self):
        storage = MemoryStorage()
        call_count = 0

        @cached(version="1", storage=storage)
        def fn_v1(x: int) -> int:
            nonlocal call_count
            call_count += 1
            return x

        @cached(version="2", storage=storage)
        def fn_v2(x: int) -> int:
            nonlocal call_count
            call_count += 1
            return x

        fn_v1(5)
        fn_v2(5)
        assert call_count == 2  # different versions = different keys

    def test_return_value_tagged_for_lineage(self):
        storage = MemoryStorage()

        @cached(storage=storage)
        def fn(x: int) -> list:
            return [x, x + 1]

        result = fn(10)
        assert get_tag(result) is not None

    def test_cached_result_retagged_on_hit(self):
        storage = MemoryStorage()

        @cached(storage=storage)
        def fn(x: int) -> list:
            return [x]

        r1 = fn(7)
        tag1 = get_tag(r1)
        r2 = fn(7)  # cache hit
        tag2 = get_tag(r2)
        assert tag1 == tag2

    def test_lineage_flows_to_downstream(self):
        storage = MemoryStorage()

        @cached(storage=storage)
        def upstream(x: int) -> list:
            return [x]

        @cached(storage=storage)
        def downstream(data: list) -> int:
            return data[0]

        r = upstream(42)
        result = downstream(r)
        assert result == 42
        # second call hits cache via lineage key
        result2 = downstream(r)
        assert result2 == 42

    def test_no_decorator_args(self, tmp_path, monkeypatch):
        # @cached without () should work; LocalStorage defaults to .kart/cache in cwd
        monkeypatch.chdir(tmp_path)
        call_count = 0

        @cached
        def fn(x: int) -> int:
            nonlocal call_count
            call_count += 1
            return x

        fn(1)
        fn(1)
        assert call_count == 1

    def test_kwargs_cached(self):
        storage = MemoryStorage()
        call_count = 0

        @cached(storage=storage)
        def fn(x: int, y: int = 0) -> int:
            nonlocal call_count
            call_count += 1
            return x + y

        fn(1, y=2)
        fn(1, y=2)
        assert call_count == 1

    def test_different_kwargs_different_cache(self):
        storage = MemoryStorage()
        call_count = 0

        @cached(storage=storage)
        def fn(x: int, y: int = 0) -> int:
            nonlocal call_count
            call_count += 1
            return x + y

        fn(1, y=2)
        fn(1, y=3)
        assert call_count == 2

    def test_custom_key_function(self):
        storage = MemoryStorage()
        call_count = 0

        @cached(storage=storage, key=lambda x: str(x % 2))
        def fn(x: int) -> int:
            nonlocal call_count
            call_count += 1
            return x

        fn(2)
        fn(4)  # same key as fn(2) since 4%2 == 2%2 == 0
        assert call_count == 1
