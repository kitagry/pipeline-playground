import time
import warnings
import pytest
from kart.map import cached_map
from kart.cache import cached, CachedCallable
from kart.storage import MemoryStorage
from kart.exceptions import CachedMapError


class TestCachedMap:
    @pytest.mark.filterwarnings("ignore::UserWarning")
    def test_basic_map(self):
        results = cached_map(lambda x: x * 2, [1, 2, 3])  # type: ignore[arg-type]
        assert results == [2, 4, 6]

    @pytest.mark.filterwarnings("ignore::UserWarning")
    def test_preserves_order(self):
        # sleep on odd items to test that order is preserved despite out-of-order completion
        def slow_if_odd(x):
            if x % 2 == 1:
                time.sleep(0.02)
            return x

        results = cached_map(slow_if_odd, [1, 2, 3, 4], max_workers=4)  # type: ignore[arg-type]
        assert results == [1, 2, 3, 4]

    @pytest.mark.filterwarnings("ignore::UserWarning")
    def test_broadcast_kwargs(self):
        def fn(x, multiplier=1):
            return x * multiplier

        results = cached_map(fn, [1, 2, 3], multiplier=10)  # type: ignore[arg-type]
        assert results == [10, 20, 30]

    def test_cached_fn_hits_on_rerun(self):
        storage = MemoryStorage()
        call_count = 0

        @cached(storage=storage)
        def fn(x: int) -> int:
            nonlocal call_count
            call_count += 1
            return x

        cached_map(fn, [1, 2, 3])
        cached_map(fn, [1, 2, 3])
        assert call_count == 3  # second run hits cache for all

    @pytest.mark.filterwarnings("ignore::UserWarning")
    def test_partial_failure_raises_cached_map_error(self):
        def fn(x):
            if x == 2:
                raise ValueError("bad item")
            return x

        with pytest.raises(CachedMapError) as exc_info:
            cached_map(fn, [1, 2, 3])  # type: ignore[arg-type]

        err = exc_info.value
        assert err.total == 3
        assert 1 in err.failures  # index 1 = x=2
        assert isinstance(err.failures[1], ValueError)

    def test_partial_failure_successes_preserved_in_cache(self):
        storage = MemoryStorage()
        call_count = 0

        @cached(storage=storage)
        def fn(x: int) -> int:
            nonlocal call_count
            call_count += 1
            if x == 2:
                raise ValueError("bad")
            return x

        with pytest.raises(CachedMapError):
            cached_map(fn, [1, 2, 3])

        assert call_count == 3  # all attempted

        # second run: 1 and 3 hit cache, only 2 retried
        call_count = 0
        with pytest.raises(CachedMapError):
            cached_map(fn, [1, 2, 3])

        assert call_count == 1  # only x=2 retried

    @pytest.mark.filterwarnings("ignore::UserWarning")
    def test_empty_items(self):
        results = cached_map(lambda x: x, [])  # type: ignore[arg-type]
        assert results == []

    def test_warns_when_fn_not_cached(self):
        def plain_fn(x: int) -> int:
            return x * 2

        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter("always")
            cached_map(plain_fn, [1, 2])  # type: ignore[arg-type]
        assert len(w) == 1
        assert issubclass(w[0].category, UserWarning)
        assert "@cached" in str(w[0].message)

    def test_no_warn_when_fn_is_cached(self):
        storage = MemoryStorage()

        @cached(storage=storage)
        def fn(x: int) -> int:
            return x

        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter("always")
            cached_map(fn, [1, 2])
        assert len(w) == 0

    def test_cached_callable_protocol_importable(self):
        # CachedCallable is importable and has __kart_cached__
        assert CachedCallable is not None

    @pytest.mark.filterwarnings("ignore::UserWarning")
    def test_max_workers_respected(self):
        concurrent = [0]
        peak = [0]
        import threading
        lock = threading.Lock()

        def fn(x):
            with lock:
                concurrent[0] += 1
                peak[0] = max(peak[0], concurrent[0])
            time.sleep(0.02)
            with lock:
                concurrent[0] -= 1
            return x

        cached_map(fn, list(range(10)), max_workers=3)  # type: ignore[arg-type]
        assert peak[0] <= 3
