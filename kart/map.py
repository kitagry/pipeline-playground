from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Callable, Iterable, TypeVar

from kart.exceptions import CachedMapError, _Missing

R = TypeVar("R")
T = TypeVar("T")


def cached_map(
    fn: Callable[..., R],
    items: Iterable[T],
    *,
    max_workers: int = 4,
    progress: bool = False,
    **broadcast: Any,
) -> list[R]:
    items_list = list(items)
    if not items_list:
        return []

    if progress:  # pragma: no cover
        try:
            from tqdm import tqdm
            items_list = list(tqdm(items_list, total=len(items_list)))
        except ImportError:
            pass

    successes: list[Any] = [_Missing] * len(items_list)
    failures: dict[int, Exception] = {}

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_to_index = {
            executor.submit(fn, item, **broadcast): i
            for i, item in enumerate(items_list)
        }
        for future in as_completed(future_to_index):
            i = future_to_index[future]
            exc = future.exception()
            if exc is not None:
                failures[i] = exc
            else:
                successes[i] = future.result()

    if failures:
        raise CachedMapError(
            total=len(items_list),
            successes=successes,
            failures=failures,
        )

    return successes  # type: ignore[return-value]
