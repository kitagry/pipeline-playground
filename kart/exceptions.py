_Missing = object()


class CachedMapError(Exception):
    def __init__(self, total: int, successes: list, failures: dict):
        self.total = total
        self.successes = successes
        self.failures = failures
        super().__init__(f"{len(failures)}/{total} items failed")


class TaskTimeoutError(Exception):
    pass


class CacheKeyError(Exception):
    pass
