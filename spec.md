# kart — Task Runner Specification

> Working name: `kart`. Final name TBD; rename freely before publishing.

A task runner / persistent-cache library for Python data and ML pipelines. Designed as a clean-break replacement for [gokart](https://github.com/m3dev/gokart) without inheriting Luigi.

---

## 1. Motivation

`gokart` works well for static DAGs but becomes painful when:

- Dependencies are determined at runtime (BigQuery row counts, classification branches, recursive workflows).
- The unit of caching is **finer** than the unit of orchestration (e.g. one cache entry per row in a fan-out LLM pipeline).
- Class-based `Task` boilerplate (`requires` / `run` / `output` / parameters) outweighs the actual logic.

In real codebases users escape Luigi's static DAG by calling `gokart.build()` imperatively from inside `run()`. That pattern works but inherits class boilerplate, loses type safety, and serialises fan-out unless wrapped in another fan-in `Task`.

`kart` accepts the imperative model from the start and decouples *caching* from *orchestration*.

---

## 2. Goals & Non-goals

### Goals

- **Function-based API** — pipelines are plain Python functions; dependencies are normal function calls.
- **Imperative / dynamic DAG** — runtime branching, loops, fan-out are first-class.
- **Decoupled `@cached` and `@task`** — caching is a standalone library; orchestration is opt-in.
- **Per-item caching primitive** — `cached_map` for fan-out workloads (LLM, HTTP, etc.).
- **Pluggable storage** — local FS, S3, GCS via a small `Storage` protocol.
- **Zero-DB state** — cache is just files; no SQLite, no schema, no migrations.
- **CLI-first ergonomics** — like `make` or `git`; readable from the terminal.
- **No Luigi**, no scheduler, no UI.

### Non-goals (v1)

- Web UI / dashboard.
- Persistent run history queryable across sessions.
- Distributed execution (Ray/Dask).
- async-as-default. Sync + threads is the primary execution model; async is an opt-in alternative.
- Cross-machine cache coordination beyond what shared object storage provides.
- Schema migration framework (no DB → not needed in v1).
- Mutation enforcement (frozen returns). Documented as undefined behaviour.

---

## 3. Architecture Overview

Three independent abstractions composed by the runtime:

```
┌──────────────────────────────────────────────────────┐
│                    User code                         │
│   @cached, @task, cached_map (function-based DAG)    │
└──────────────────────────────────────────────────────┘
                           │
        ┌──────────────────┼───────────────────┐
        ▼                  ▼                   ▼
   ┌─────────┐       ┌───────────┐      ┌───────────┐
   │ KeyPol. │       │ Serializer│      │  Storage  │
   │ lineage │       │  pickle   │      │  local    │
   │ content │       │  parquet  │      │  s3       │
   │ pickle  │       │  json     │      │  gcs      │
   └─────────┘       └───────────┘      └───────────┘
```

- **KeyPolicy** decides the cache key for a call.
- **Serializer** turns return values into bytes and back.
- **Storage** is a key/value bytes backend.

These are orthogonal and pluggable. The user typically sets defaults in `pyproject.toml` and overrides per-function when needed.

---

## 4. Public API

All public symbols importable from the top-level package: `from kart import ...`.

### 4.1 `@cached`

Persistent cache for a pure function.

```python
def cached(
    fn: Callable[..., R] | None = None,
    *,
    version: str = "0",
    storage: Storage | None = None,
    serializer: Serializer | None = None,
    profile: str | None = None,
    key: Callable[..., str] | None = None,
) -> Callable[..., R]: ...
```

**Parameters**

| Name | Default | Purpose |
|---|---|---|
| `version` | `"0"` | Manual cache-busting string; bump when semantics change. |
| `storage` | global default | Override storage backend per function. |
| `serializer` | auto from return type | Override serializer per function. |
| `profile` | `None` | Reference a `[tool.kart.profiles.<name>]` config block. |
| `key` | `None` | Override the entire key-derivation function. Receives the same args/kwargs and must return a stable string. |

**Behaviour**

1. On call, derive cache key (see §5).
2. If `storage.exists(key)` → load via `serializer.decode` and return.
3. Else → call the function, encode the result, `storage.put`, then return.
4. The returned value is *tagged* in-process with its cache key so downstream `@cached` calls can use lineage hashing.

**Usage**

```python
@cached
def f(x: int) -> str: ...

@cached(version="2")
def g(x: int) -> str: ...
```

### 4.2 `@task`

Orchestration wrapper. **Independent of `@cached`** — compose freely.

```python
def task(
    fn: Callable[..., R] | None = None,
    *,
    retry: int = 0,
    retry_delay: float = 0.0,
    timeout: float | None = None,
    log_args: bool = True,
    log_result: bool = False,
) -> Callable[..., R]: ...
```

**Parameters**

| Name | Default | Purpose |
|---|---|---|
| `retry` | `0` | Number of retries on exception. |
| `retry_delay` | `0.0` | Seconds between retries. v1: constant. v2 may add backoff. |
| `timeout` | `None` | Hard timeout in seconds. Raises `TaskTimeoutError`. |
| `log_args` | `True` | Include args in the `start` event log. |
| `log_result` | `False` | Include result in the `success` event log. Off by default (results may be huge). |

**Behaviour**

- Emits structured JSON-Lines events to stderr around the call (see §11).
- On exception within retry budget, sleeps `retry_delay` and retries.
- On final failure, emits an `error` event and re-raises.

**Stacking order**

Recommended: `@task` outside `@cached`.

```python
@task(retry=3)   # outer: retries on cache miss + run
@cached          # inner: cache short-circuits before retry triggers
def f(x): ...
```

The inverse stacking is allowed but means retries fire before cache lookup, which is rarely useful. Document the convention; do not enforce.

### 4.3 `cached_map`

Parallel map with per-item `@cached` semantics.

```python
def cached_map(
    fn: Callable[..., R],
    items: Iterable[T],
    *,
    max_workers: int = 4,
    progress: bool = False,
    **broadcast: Any,
) -> list[R]: ...
```

**Parameters**

| Name | Default | Purpose |
|---|---|---|
| `fn` | — | Per-item function. Typically `@cached`-decorated. |
| `items` | — | Iterable of items. Each becomes one call. |
| `max_workers` | `4` | ThreadPoolExecutor size. |
| `progress` | `False` | Show tqdm progress bar (optional dep). |
| `**broadcast` | — | Constant kwargs passed to every call. Lineage tags flow through. |

**Behaviour**

1. For each `item`, schedule `fn(item, **broadcast)` on a `ThreadPoolExecutor(max_workers)`.
2. Drain futures as they complete; preserve original order in the result.
3. Per-item `@cached` decorators handle persistence individually.
4. **On exception**: do not cancel in-flight futures. Wait for all to finish (successes are persisted via their own `@cached`). After all futures resolve, if any failed, raise `CachedMapError`.
5. Re-running `cached_map` after a partial failure picks up only the failed items via cache hits on the rest.

### 4.4 `cached_map_async` (opt-in)

```python
async def cached_map_async(
    fn: Callable[..., Awaitable[R]],
    items: Iterable[T],
    *,
    max_concurrency: int = 10,
    progress: bool = False,
    **broadcast: Any,
) -> list[R]: ...
```

Same semantics as `cached_map` but accepts an async callable and uses `asyncio.Semaphore` for concurrency control. Defer to a later milestone if needed; not on the v1 critical path.

### 4.5 Exceptions

```python
class CachedMapError(Exception):
    total: int                          # number of input items
    successes: list[Any | _Missing]     # original-order; _Missing where failed
    failures: dict[int, Exception]      # index → exception

class TaskTimeoutError(Exception): ...
class CacheKeyError(Exception): ...     # raised when lineage hash fails for unknown reason

_Missing = object()  # sentinel
```

### 4.6 `configure`

Override pyproject defaults at runtime.

```python
def configure(
    *,
    storage: Storage | None = None,
    serializers: list[Serializer] | None = None,
    project: str | None = None,
) -> None: ...
```

Used in tests and one-off scripts. Production code typically uses `pyproject.toml`.

---

## 5. Cache Key Derivation

### 5.1 Inputs

Cache key for a `@cached` call is computed from:

1. **Function identity**: `f"{fn.__module__}.{fn.__qualname__}"`.
2. **Version string**: from `@cached(version=...)`, default `"0"`.
3. **Argument digests**: ordered list of digests, one per positional arg, plus a sorted list of `(name, digest)` for keyword args.

### 5.2 Per-arg digest

For each argument, choose one of three strategies:

1. **Lineage hash (preferred)** — if the argument has an in-process lineage tag attached, use that tag directly. Tags are created when a `@cached` function returns; the runtime maintains a `{id(obj): cache_key}` map for the duration of the process.
2. **Content hash (primitives)** — for `str | int | float | bool | None | bytes`, and tuples/frozensets thereof: SHA256 of a canonical encoding (e.g. `repr` for primitives, recursive for tuples).
3. **Pickle hash (fallback)** — for arbitrary objects: SHA256 of `pickle.dumps(obj, protocol=5)`. Emit a `warning` log event the first time per `(function, arg_index)` so users can opt for explicit `key=` if needed.

Order of attempts: lineage → primitive → pickle.

### 5.3 Final key

```
key = sha256(
    function_id || "\0" ||
    version || "\0" ||
    args_digest || "\0" ||
    kwargs_digest
).hexdigest()[:32]   # 32 hex chars = 128 bits
```

128 bits is plenty for collision avoidance and keeps paths short.

### 5.4 Lineage tagging implementation notes

- Maintain a process-global `WeakKeyDictionary` (or `{id: key}` with explicit lifetime) mapping returned objects to their cache keys.
- When `@cached` decoded result has a lineage tag from cache load, attach the same tag.
- Mutability: not enforced. Documented as "do not mutate values returned from `@cached` functions before passing them downstream". Violation results in stale cache hits.

### 5.5 `key=` override

If `@cached(key=...)` is provided, that callable receives `(*args, **kwargs)` and must return a stable string. The function-identity and version still prefix the resulting key. Use this to cheaply key on a small subset (e.g. `lambda df: df["id"].sum()`).

---

## 6. Storage Backend

### 6.1 Protocol

```python
class Storage(Protocol):
    def get(self, key: str) -> bytes | None: ...
    def put(self, key: str, value: bytes) -> None: ...
    def exists(self, key: str) -> bool: ...
    def delete(self, key: str) -> None: ...
    def list(self, prefix: str = "") -> Iterable[str]: ...
```

`key` is a relative path including subdirectories: `"{module}/{function}/{cache_key}.{ext}"`. Backends are responsible for translating into their native namespace.

### 6.2 Built-in backends

| Class | Init |  Notes |
|---|---|---|
| `LocalStorage(root: str | Path = ".kart/cache")` | Filesystem | Atomic writes via temp + rename. Default. |
| `S3Storage(uri: str, *, profile: str | None = None)` | `boto3` (optional dep) | Uses `boto3.client("s3")`; profile is AWS profile. |
| `GCSStorage(uri: str)` | `google-cloud-storage` (optional dep) | |
| `MemoryStorage()` | `dict` | For tests. |

### 6.3 Atomic writes

Local backend writes to `{path}.tmp.{random}` then `os.rename` to final path. Object-storage backends are atomic per single-object PUT.

### 6.4 Optional deps

- `boto3` for `S3Storage`
- `google-cloud-storage` for `GCSStorage`
- `pyarrow` for `ParquetSerializer`
- `tqdm` for `progress=True`

Installable via extras: `pip install kart[s3]`, `kart[gcs]`, `kart[parquet]`, `kart[all]`.

Lazy-import inside the backend constructor so the core package stays dependency-free.

---

## 7. Serializer

### 7.1 Protocol

```python
class Serializer(Protocol):
    extension: str

    def encode(self, value: Any) -> bytes: ...
    def decode(self, data: bytes) -> Any: ...
    def matches(self, type_hint: type) -> bool: ...
```

### 7.2 Auto-dispatch

When `serializer=` is not specified, `@cached` inspects the function's return-type annotation and picks the first registered serializer whose `matches()` returns `True`. Order matters; later registrations take precedence within the same priority bucket.

Default registration order (first match wins):

1. `ParquetSerializer` — matches `pd.DataFrame`.
2. `JsonSerializer` — matches `dict`, `list`, `tuple` of JSON-safe types (best-effort static check).
3. `MsgpackSerializer` — optional, off by default.
4. `PickleSerializer` — fallback, always matches.

If no return-type annotation exists, fall back to `PickleSerializer`.

### 7.3 Built-in serializers

| Class | extension | Notes |
|---|---|---|
| `PickleSerializer` | `pkl` | `pickle.HIGHEST_PROTOCOL`. |
| `JsonSerializer` | `json` | `json.dumps`, UTF-8. |
| `ParquetSerializer` | `parquet` | `pyarrow.parquet`. |
| `MsgpackSerializer` | `msgpack` | `msgpack` lib (optional). |

---

## 8. Cache Layout

### 8.1 Path scheme

```
{storage_root}/
└── {project_namespace}/      # only when storage is shared across projects
    └── {module}/
        └── {function}/
            └── {cache_key}.{extension}
```

Example, local:

```
.kart/cache/
└── pipeline/
    ├── load_rows/
    │   └── 7c4e9f1a3b8d2e6f.parquet
    └── classify_row/
        ├── ab12cd34ef567890.pkl
        └── 90ef786543cd2143.pkl
```

Example, S3 with project namespace:

```
s3://my-bucket/kart-cache/msg-classifier/pipeline/classify_row/ab12cd34ef567890.pkl
```

### 8.2 Project namespace

- If storage backend is **default project-local** (`.kart/cache/`) → no namespace prefix needed.
- If storage backend is shared (S3/GCS) → prefix with `{project}` from `[tool.kart] project`. Falls back to `pyproject.toml` project name, then directory name.
- `[tool.kart.profiles.<name>] namespace = "global"` opts out of the namespace prefix for that profile (used to share LLM caches across projects).

---

## 9. CLI Specification

Entry point: `kart`.

### 9.1 Commands

| Command | Behaviour |
|---|---|
| `kart run MODULE:FUNC [--PARAM VALUE ...]` | Import `MODULE`, call `FUNC(**params)`. Type-coerce values from type hints. Exit 0 on success, 1 on exception. |
| `kart dry-run MODULE:FUNC [...]` | Best-effort preview of which `@cached` calls would hit/miss. Defer to last milestone; may be marked experimental. |
| `kart cache list [--func NAME] [--module NAME]` | List cache entries from default storage. |
| `kart cache invalidate NAME` | Delete cache entries for the given function name (matches `--func`). |
| `kart cache clear` | Delete all cache entries. Confirms unless `--yes`. |
| `kart cache size` | Total bytes used. Per-function breakdown with `--by-func`. |
| `kart init` | Create `.kart/`, append `.kart/` to `.gitignore`, add `[tool.kart]` skeleton to `pyproject.toml`. |

### 9.2 Argument parsing

For `kart run`:

- `MODULE` is a Python file path or dotted module name.
- `FUNC` is the attribute name.
- Remaining args are parsed as `--key value` and matched against the function's parameter list.
- Type coercion follows the parameter's annotation:
  - `int`, `float`, `bool` → standard parsing.
  - `list[T]` → comma-separated or repeated `--key v1 --key v2` (decide; recommend repeated for clarity).
  - `dict`, complex types → JSON literal.
- Defaults from the function signature apply for missing args.
- Unknown args cause an error.

### 9.3 Exit codes

- `0` — success
- `1` — function raised
- `2` — invocation error (bad args, module not found)
- `130` — interrupted (SIGINT)

---

## 10. Configuration

### 10.1 Sources, ordered (low → high precedence)

1. `pyproject.toml` `[tool.kart]` section in the project root (auto-discovered).
2. Environment variables `KART_*`.
3. `kart.configure(...)` calls at runtime.

### 10.2 `pyproject.toml` schema

```toml
[tool.kart]
project = "my-project"   # optional; defaults to dir name

[tool.kart.storage]
type = "local" | "s3" | "gcs"
uri = "s3://bucket/prefix/"   # for s3/gcs
root = ".kart/cache"          # for local

[tool.kart.serializers]
default = "pickle"            # fallback when no annotation match

[tool.kart.profiles.<name>]
type = "..."
uri = "..."
namespace = "project" | "global"   # default "project"

[tool.kart.logging]
sink = "stderr" | "null" | "/path/to/file"
log_args = true
log_result = false
```

### 10.3 Environment variables

| Var | Effect |
|---|---|
| `KART_STORAGE_TYPE` | Override storage type. |
| `KART_STORAGE_URI` | Override storage URI/root. |
| `KART_PROJECT` | Override project namespace. |
| `KART_LOG_SINK` | `stderr`, `null`, or a path. |

### 10.4 Project-root discovery

Walk up from `cwd` looking for, in order:

1. `.kart/` directory
2. `pyproject.toml`

If neither found, fall back to `cwd`. Use this directory as the base for `.kart/cache/` and configuration loading.

---

## 11. Logging Specification

### 11.1 Format

JSON Lines on stderr (default), one event per line.

### 11.2 Schema

```json
{
  "ts": "2026-05-04T10:00:00.123Z",
  "level": "info" | "warn" | "error",
  "task": "module.function",
  "event": "start" | "success" | "error" | "retry"
         | "cache_hit" | "cache_miss" | "cache_write"
         | "map_progress" | "map_done",
  "duration_ms": 1234,
  "args": { ... },
  "result_summary": "...",
  "error": "...",
  "cache_key": "abc123...",
  "extra": { ... }
}
```

Field rules:

- `ts`, `level`, `event` always present.
- `task` present for events tied to a specific function.
- `duration_ms` present on `success`, `error`, `cache_hit`, `cache_miss`, `cache_write`.
- `args` present on `start` if `log_args=True`.
- `result_summary` present on `success` if `log_result=True`. Should be a short string, not a dump of the value.
- `cache_key` present on cache events.

### 11.3 Sink

Default: stderr. Configurable via `[tool.kart.logging] sink` or `KART_LOG_SINK`. Implementations:

- `stderr` — write to `sys.stderr`.
- `null` — discard.
- `/path/to/file` — append to file. Caller is responsible for log rotation.

---

## 12. Examples

### 12.1 Basic pipeline

```python
# pipeline.py
from kart import task, cached, cached_map
import pandas as pd

@cached
def load_rows(query: str) -> pd.DataFrame:
    from google.cloud import bigquery
    return bigquery.Client().query(query).to_dataframe()

@cached(version="3")
def classify_row(row: dict, prompt_template: str) -> dict:
    import anthropic
    msg = prompt_template.format(message=row["message"])
    res = anthropic.Anthropic().messages.create(
        model="claude-sonnet-4-5",
        max_tokens=128,
        messages=[{"role": "user", "content": msg}],
    )
    return {"row_id": row["id"], "label": res.content[0].text.strip()}

@cached
def summarize(results: list[dict]) -> pd.DataFrame:
    return pd.DataFrame(results).groupby("label").size().reset_index(name="count")

@task
def write_to_bq(df: pd.DataFrame, table: str) -> None:
    from google.cloud import bigquery
    bigquery.Client().load_table_from_dataframe(df, table).result()

@task
def main(query: str, output_table: str = "myproj.ds.classifications") -> pd.DataFrame:
    rows = load_rows(query)
    prompt = "Classify this customer message into one of: billing, bug, feature, other.\n\n{message}"
    results = cached_map(
        classify_row,
        rows.to_dict("records"),
        prompt_template=prompt,
        max_workers=20,
        progress=True,
    )
    summary = summarize(results)
    write_to_bq(summary, output_table)
    return summary
```

Invoke:

```
kart run pipeline.py:main --query "SELECT id, message FROM proj.ds.tickets LIMIT 1000"
```

### 12.2 Using a profile (cross-project shared LLM cache)

`pyproject.toml`:

```toml
[tool.kart.profiles.shared_llm]
type = "s3"
uri = "s3://shared-bucket/llm-cache/"
namespace = "global"
```

Code:

```python
@cached(profile="shared_llm")
def llm_call(prompt: str, model: str) -> str: ...
```

### 12.3 Migration from gokart fan-out pattern

Before:

```python
class CallLLMByOne(gokart.TaskOnKart):
    prompt = luigi.Parameter()
    def run(self):
        self.dump(llm(self.prompt))

class SummarizeLLM(gokart.TaskOnKart):
    tasks = gokart.ListTaskOnKartParameter()
    def run(self):
        self.dump(pd.concat(self.load("tasks")))

class CallLLM(gokart.TaskOnKart):
    prompts = luigi.ListParameter()
    def run(self):
        tasks = [CallLLMByOne(prompt=p) for p in self.prompts]
        self.dump(gokart.build(SummarizeLLM(tasks=tasks)))
```

After:

```python
@cached
def call_llm_by_one(prompt: str) -> str:
    return llm(prompt)

@cached
def call_llm(prompts: list[str]) -> pd.DataFrame:
    results = cached_map(call_llm_by_one, prompts, max_workers=20)
    return pd.concat(results)
```

---

## 13. Implementation Roadmap

Each milestone is a self-contained slice with clear acceptance criteria. Implement in order.

### M0 — Project skeleton

- Package layout: `kart/__init__.py`, `kart/cache.py`, `kart/storage.py`, `kart/serializer.py`, `kart/key.py`, `kart/task.py`, `kart/map.py`, `kart/cli.py`, `kart/config.py`, `kart/log.py`.
- `pyproject.toml` with extras: `s3`, `gcs`, `parquet`, `progress`, `all`.
- `pytest` setup.

**Done when**: `pip install -e .` succeeds; `pytest` runs (no tests yet).

### M1 — `Storage` + `LocalStorage` + `MemoryStorage`

- Implement the protocol and two backends.
- Atomic writes for local.
- Tests: round-trip, exists, delete, list.

**Done when**: 100% coverage on `storage.py`.

### M2 — `Serializer` + Pickle/Json + auto-dispatch registry

- Implement the protocol and `PickleSerializer`, `JsonSerializer`.
- Implement registry with type-hint matching.
- Tests: round-trip per serializer; correct dispatch for `dict`, `list`, custom class.

**Done when**: known types route to the right serializer; fallback to pickle works.

### M3 — Cache key derivation

- Implement `key.py`:
  - lineage tag map (process-global, weak references).
  - primitive content hashing.
  - pickle fallback with one-time warning per `(function, arg_index)`.
- Tests: lineage flows through; primitives hash deterministically; same call → same key; different version → different key.

**Done when**: deterministic key tests pass; lineage flow validated end-to-end (a → b → c with all `@cached`).

### M4 — `@cached` decorator

- Wire key derivation + storage + serializer.
- Cache hit → load + decode + retag.
- Cache miss → call + encode + store + tag.
- Emits `cache_hit` / `cache_miss` / `cache_write` log events.
- Tests: hit/miss, different return types, version bump invalidates.

**Done when**: example M4 pipeline runs and re-runs hit cache.

### M5 — `ParquetSerializer`

- Lazy import `pyarrow`.
- Register with priority above pickle for `pd.DataFrame`.
- Tests: round-trip a non-trivial DataFrame; missing pyarrow gives a clear error.

**Done when**: `@cached` returning `pd.DataFrame` writes parquet by default.

### M6 — `@task` decorator

- Structured logging on `start` / `success` / `error` / `retry`.
- Retry loop with delay.
- Timeout via `concurrent.futures` or `signal` (process platform-aware; threaded timeout via supervisor).
- Tests: retry count, timeout fires, log events emitted.

**Done when**: `@task @cached` composition works as documented.

### M7 — `cached_map`

- ThreadPoolExecutor.
- Broadcast kwargs.
- "in-flight completes, then aggregate raise" error semantics.
- `progress=True` via tqdm (lazy import).
- Tests: parallelism (timing-based), partial-failure semantics, re-run after partial failure hits cache for successes.

**Done when**: example pipeline's `cached_map(classify_row, ...)` works; partial failure scenario has a regression test.

### M8 — Logging plumbing

- `log.py` with sink dispatch (stderr / null / file path).
- JSON Lines emitter shared across `@cached`, `@task`, `cached_map`.
- Configurable from `pyproject.toml` and `KART_LOG_SINK`.

**Done when**: events match the schema in §11.

### M9 — Configuration

- `config.py`: project-root discovery, pyproject parsing, env var overlay, runtime `configure()`.
- Tests: precedence order; missing pyproject falls back to defaults.

**Done when**: storage / serializer / log sink all respect config.

### M10 — CLI

- `cli.py` using `argparse` (no Click; keep deps thin).
- Subcommands: `run`, `cache list/invalidate/clear/size`, `init`.
- Type coercion for `run` based on the target function's annotations.
- Tests: each subcommand on a small fixture project.

**Done when**: `kart run ...` executes the example pipeline end-to-end.

### M11 — `S3Storage`

- Lazy `boto3` import.
- Uses `boto3.client("s3")`; profile via `Session(profile_name=...)`.
- Tests: against `moto` mock.

**Done when**: pipeline works with `KART_STORAGE_URI=s3://...`.

### M12 — `GCSStorage`

- Symmetric with M11, against `google-cloud-storage`.
- Tests with `gcsfs` mock or a vendored fake.

### M13 — Profiles

- Multiple named storage configurations.
- `@cached(profile=...)` resolution.
- `namespace = "global"` skips project prefix.

### M14 — `cached_map_async` (optional)

- Async variant. Document as opt-in. May ship in v0.2.

### M15 — `dry-run` (experimental)

- Walk the call graph by partial execution: run upstream `@cached` calls (cache-only path), accumulate cache keys, report which would miss.
- Expect rough edges; ship as `kart dry-run --experimental`.

---

## 14. Out of Scope (v1)

- Web UI / dashboard
- Persistent run history beyond stderr logs
- Multi-machine state coordination beyond shared object storage
- Distributed compute (Ray, Dask)
- Schema migrations
- Mutation enforcement on returned values (`frozen` mode)
- `@task` features beyond retry / timeout / logging (no callbacks, no hooks)

If users request these, revisit in v0.2+.

---

## 15. Open Questions / Future Work

1. **Static type checking for `cached_map` broadcast kwargs.** Currently untyped (same problem as Prefect's `.map`). Could ship a `functools.partial`-based variant for stricter typing.
2. **Pickle hash performance** for very large fallback args. May need a sampling strategy or explicit `key=` recommendation in docs.
3. **Lineage tag persistence across processes.** Tags are in-memory only; cross-process reuse falls back to content hash. Could persist `{cache_key → upstream_key_chain}` in a sidecar for advanced use cases.
4. **`@cached` + generators / streaming.** Out of scope for v1; document.
5. **Retry backoff strategies.** v1 ships constant delay only.
6. **Concurrent writes to the same cache key.** Last-writer-wins is fine for pure functions but not formally specified. Consider lockfile or optimistic skip if `exists()` after entering the function body.

---

## 16. Glossary

- **Cache key**: a 128-bit SHA256-derived hex string identifying a `@cached` call.
- **Lineage hash**: cache-key-derived digest used in place of content hashing when an argument was produced by a `@cached` call in the same process.
- **Profile**: a named storage configuration in `pyproject.toml`, referenced via `@cached(profile=...)`.
- **Project namespace**: a string prefix (typically the project name) inserted into cache paths when storage is shared across projects.

---

## 17. Migration Notes from gokart

| gokart | kart |
|---|---|
| `class T(gokart.TaskOnKart)` | `@cached` or `@task` on a function |
| `luigi.Parameter()` | function argument with type hint |
| `requires()` | normal function call inside the body |
| `run()` | the function body itself |
| `output()` / `self.dump()` | return value; serializer auto-picked |
| `gokart.build(T(...))` | `t(...)` (function call) |
| `gokart.ListTaskOnKartParameter` | `list[T]` argument |
| Fan-in wrapper class for parallelism | `cached_map(...)` |
| `TaskInstanceParameter` | function arguments are values, not task instances |
| `luigi.cfg` | `[tool.kart]` in `pyproject.toml` |

---

## 18. Acceptance Test (end-to-end)

Implement `examples/pipeline.py` from §12.1 and verify:

1. First run: all tasks miss, all cache files written.
2. Second run with same query: top-level `main`'s `load_rows` and `classify_row(row, prompt)` for each row hit cache. `summarize` hits cache (lineage). `write_to_bq` runs (no cache).
3. Modify prompt template (bump `version="3"` → `"4"` on `classify_row`): all `classify_row` miss, `load_rows` hits, `summarize` misses (input changed → lineage chain changes).
4. Inject failure on every 100th row: re-run shows successes preserved, only failed rows retried.
5. `kart cache invalidate classify_row` removes only those entries; rerun retries them.
