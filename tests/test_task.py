import time
import pytest
from kart.task import task
from kart.exceptions import TaskTimeoutError


class TestTaskDecorator:
    def test_basic_call(self):
        @task
        def fn(x: int) -> int:
            return x * 2

        assert fn(3) == 6

    def test_no_decorator_args(self):
        @task
        def fn(x: int) -> int:
            return x

        assert fn(5) == 5

    def test_retry_on_exception(self):
        call_count = 0

        @task(retry=2)
        def flaky():
            nonlocal call_count
            call_count += 1
            if call_count < 3:
                raise ValueError("not yet")
            return "ok"

        result = flaky()
        assert result == "ok"
        assert call_count == 3

    def test_retry_exhausted_raises(self):
        call_count = 0

        @task(retry=2)
        def always_fails():
            nonlocal call_count
            call_count += 1
            raise ValueError("always")

        with pytest.raises(ValueError, match="always"):
            always_fails()
        assert call_count == 3  # 1 initial + 2 retries

    def test_retry_delay(self):
        call_count = 0

        @task(retry=1, retry_delay=0.05)
        def flaky():
            nonlocal call_count
            call_count += 1
            if call_count < 2:
                raise ValueError("once")
            return "ok"

        start = time.monotonic()
        flaky()
        elapsed = time.monotonic() - start
        assert elapsed >= 0.05

    def test_timeout_raises(self):
        @task(timeout=0.05)
        def slow():
            time.sleep(1)
            return "done"

        with pytest.raises(TaskTimeoutError):
            slow()

    def test_timeout_fast_function_passes(self):
        @task(timeout=1.0)
        def fast():
            return 42

        assert fast() == 42

    def test_stacking_with_cached(self):
        from kart.cache import cached
        from kart.storage import MemoryStorage

        storage = MemoryStorage()
        call_count = 0

        @task(retry=1)
        @cached(storage=storage)
        def fn(x: int) -> int:
            nonlocal call_count
            call_count += 1
            return x

        fn(7)
        fn(7)
        assert call_count == 1  # cache hit on second call
