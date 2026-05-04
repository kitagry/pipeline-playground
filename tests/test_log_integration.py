"""ログが @cached / @task / cached_map から実際に emit されることを確認"""
import json
import pytest
from kart.cache import cached
from kart.task import task
from kart.map import cached_map
from kart.storage import MemoryStorage
from kart.log import configure_sink


def _parse_events(stderr: str) -> list[dict]:
    return [json.loads(line) for line in stderr.strip().splitlines() if line.strip()]


class TestCachedLogging:
    def setup_method(self):
        configure_sink("stderr")

    def test_cache_miss_emits_event(self, capsys):
        storage = MemoryStorage()

        @cached(storage=storage)
        def fn(x: int) -> int:
            return x

        fn(1)
        events = _parse_events(capsys.readouterr().err)
        event_names = [e["event"] for e in events]
        assert "cache_miss" in event_names

    def test_cache_write_emits_event(self, capsys):
        storage = MemoryStorage()

        @cached(storage=storage)
        def fn(x: int) -> int:
            return x

        fn(1)
        events = _parse_events(capsys.readouterr().err)
        assert any(e["event"] == "cache_write" for e in events)

    def test_cache_hit_emits_event(self, capsys):
        storage = MemoryStorage()

        @cached(storage=storage)
        def fn(x: int) -> int:
            return x

        fn(1)
        capsys.readouterr()  # flush first call
        fn(1)
        events = _parse_events(capsys.readouterr().err)
        assert any(e["event"] == "cache_hit" for e in events)

    def test_cache_event_has_cache_key(self, capsys):
        storage = MemoryStorage()

        @cached(storage=storage)
        def fn(x: int) -> int:
            return x

        fn(1)
        events = _parse_events(capsys.readouterr().err)
        for e in events:
            if e["event"] in ("cache_miss", "cache_write"):
                assert "cache_key" in e
                assert "task" in e

    def test_cache_hit_has_duration_ms(self, capsys):
        storage = MemoryStorage()

        @cached(storage=storage)
        def fn(x: int) -> int:
            return x

        fn(1)
        capsys.readouterr()
        fn(1)
        events = _parse_events(capsys.readouterr().err)
        hit = next(e for e in events if e["event"] == "cache_hit")
        assert "duration_ms" in hit


class TestTaskLogging:
    def setup_method(self):
        configure_sink("stderr")

    def test_start_event_emitted(self, capsys):
        @task
        def fn(x: int) -> int:
            return x

        fn(1)
        events = _parse_events(capsys.readouterr().err)
        assert any(e["event"] == "start" for e in events)

    def test_success_event_emitted(self, capsys):
        @task
        def fn(x: int) -> int:
            return x

        fn(1)
        events = _parse_events(capsys.readouterr().err)
        assert any(e["event"] == "success" for e in events)

    def test_error_event_emitted(self, capsys):
        @task
        def fn():
            raise ValueError("boom")

        with pytest.raises(ValueError):
            fn()
        events = _parse_events(capsys.readouterr().err)
        assert any(e["event"] == "error" for e in events)
        err_event = next(e for e in events if e["event"] == "error")
        assert "error" in err_event

    def test_retry_event_emitted(self, capsys):
        call_count = 0

        @task(retry=1)
        def fn():
            nonlocal call_count
            call_count += 1
            if call_count < 2:
                raise ValueError("once")
            return "ok"

        fn()
        events = _parse_events(capsys.readouterr().err)
        assert any(e["event"] == "retry" for e in events)

    def test_success_event_has_duration_ms(self, capsys):
        @task
        def fn() -> int:
            return 42

        fn()
        events = _parse_events(capsys.readouterr().err)
        success = next(e for e in events if e["event"] == "success")
        assert "duration_ms" in success

    def test_task_name_in_events(self, capsys):
        @task
        def my_named_fn() -> int:
            return 1

        my_named_fn()
        events = _parse_events(capsys.readouterr().err)
        for e in events:
            assert "task" in e
            assert "my_named_fn" in e["task"]


class TestCachedMapLogging:
    def setup_method(self):
        configure_sink("stderr")

    def test_map_done_event_emitted(self, capsys):
        storage = MemoryStorage()

        @cached(storage=storage)
        def fn(x: int) -> int:
            return x

        cached_map(fn, [1, 2, 3])
        events = _parse_events(capsys.readouterr().err)
        assert any(e["event"] == "map_done" for e in events)

    def test_map_done_has_total(self, capsys):
        storage = MemoryStorage()

        @cached(storage=storage)
        def fn(x: int) -> int:
            return x

        cached_map(fn, [1, 2, 3])
        events = _parse_events(capsys.readouterr().err)
        done = next(e for e in events if e["event"] == "map_done")
        assert done.get("extra", {}).get("total") == 3
