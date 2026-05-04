from __future__ import annotations

import argparse
import importlib.util
import inspect
import json
import sys
from pathlib import Path
from typing import Any, NoReturn


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="kart")
    sub = parser.add_subparsers(dest="subcommand")

    # kart run
    run_p = sub.add_parser("run")
    run_p.add_argument("target", help="MODULE:FUNC or path/to/file.py:FUNC")
    run_p.add_argument("params", nargs=argparse.REMAINDER)

    # kart cache
    cache_p = sub.add_parser("cache")
    cache_sub = cache_p.add_subparsers(dest="cache_cmd")

    list_p = cache_sub.add_parser("list")
    list_p.add_argument("--func", dest="func_name", default=None)
    list_p.add_argument("--module", dest="module_name", default=None)

    inv_p = cache_sub.add_parser("invalidate")
    inv_p.add_argument("func_name")

    clear_p = cache_sub.add_parser("clear")
    clear_p.add_argument("--yes", action="store_true")

    cache_sub.add_parser("size").add_argument("--by-func", action="store_true")

    sub.add_parser("init")

    ns = parser.parse_args(argv)

    # convert REMAINDER ["--x", "1", "--y", "2"] → [("x","1"), ("y","2")]
    if ns.subcommand == "run" and ns.params:
        pairs: list[tuple[str, str]] = []
        it = iter(ns.params)
        for token in it:
            if token.startswith("--"):
                key = token[2:]
                val = next(it, "")
                pairs.append((key, val))
        ns.params = pairs
    elif ns.subcommand == "run":
        ns.params = []

    return ns


def _load_function(target: str) -> Any:
    if ":" not in target:
        _exit(2, f"invalid target '{target}': expected MODULE:FUNC")

    module_part, func_name = target.rsplit(":", 1)

    # file path or dotted module name
    if module_part.endswith(".py") or "/" in module_part:
        path = Path(module_part)
        if not path.exists():
            _exit(2, f"file not found: {module_part}")
        spec = importlib.util.spec_from_file_location("_kart_loaded", path)
        module = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
        spec.loader.exec_module(module)  # type: ignore[union-attr]
    else:
        try:
            module = importlib.import_module(module_part)
        except ModuleNotFoundError as e:
            _exit(2, str(e))

    func = getattr(module, func_name, None)
    if func is None:
        _exit(2, f"function '{func_name}' not found in module")
    return func


def _coerce(value: str, annotation: Any) -> Any:
    if annotation is inspect.Parameter.empty:
        return value
    if annotation is int:
        return int(value)
    if annotation is float:
        return float(value)
    if annotation is bool:
        return value.lower() in ("1", "true", "yes")
    if annotation is list or (hasattr(annotation, "__origin__") and annotation.__origin__ is list):
        return json.loads(value)
    if annotation is dict:
        return json.loads(value)
    return value


def run_command(target: str, params: list[tuple[str, str]]) -> Any:
    func = _load_function(target)
    sig = inspect.signature(func)
    kwargs: dict[str, Any] = {}
    for key, val in params:
        param = sig.parameters.get(key)
        ann = param.annotation if param else inspect.Parameter.empty
        kwargs[key] = _coerce(val, ann)
    try:
        return func(**kwargs)
    except Exception as e:
        print(f"error: {e}", file=sys.stderr)
        sys.exit(1)


def cache_command(
    action: str,
    *,
    func_name: str | None = None,
    module_name: str | None = None,
    yes: bool = False,
    by_func: bool = False,
    storage_root: Path | None = None,
) -> None:
    from kart.storage import LocalStorage

    root = storage_root or Path(".kart/cache")
    storage = LocalStorage(root)

    if action == "list":
        prefix = ""
        if module_name:
            prefix = module_name.replace(".", "/") + "/"
        elif func_name:
            prefix = func_name + "/"
        for key in sorted(storage.list(prefix)):
            print(key)

    elif action == "invalidate":
        if not func_name:
            _exit(2, "func_name required for invalidate")
        removed = 0
        for key in list(storage.list()):
            parts = key.split("/")
            if func_name in parts:
                storage.delete(key)
                removed += 1
        print(f"removed {removed} entries")

    elif action == "clear":
        if not yes:
            answer = input("Delete all cache entries? [y/N] ")
            if answer.lower() != "y":
                return
        for key in list(storage.list()):
            storage.delete(key)
        print("cache cleared")

    elif action == "size":
        total = 0
        func_sizes: dict[str, int] = {}
        for key in storage.list():
            data = storage.get(key)
            size = len(data) if data else 0
            total += size
            if by_func:
                parts = key.split("/")
                fname = parts[-2] if len(parts) >= 2 else key
                func_sizes[fname] = func_sizes.get(fname, 0) + size
        print(f"{total} bytes")
        if by_func:
            for fname, size in sorted(func_sizes.items()):
                print(f"  {fname}: {size} bytes")


def init_command(cwd: Path | None = None) -> None:
    base = cwd or Path.cwd()
    kart_dir = base / ".kart"
    kart_dir.mkdir(exist_ok=True)

    gitignore = base / ".gitignore"
    entry = ".kart/\n"
    if gitignore.exists():
        content = gitignore.read_text()
        if ".kart/" not in content:
            gitignore.write_text(content + entry)
    else:
        gitignore.write_text(entry)

    pyproject = base / "pyproject.toml"
    skeleton = "\n[tool.kart]\n# project = \"my-project\"\n"
    if pyproject.exists():
        content = pyproject.read_text()
        if "[tool.kart]" not in content:
            pyproject.write_text(content + skeleton)
    else:
        pyproject.write_text(skeleton)

    print(f"initialized kart in {base}")


def _exit(code: int, message: str) -> NoReturn:
    print(f"kart: {message}", file=sys.stderr)
    sys.exit(code)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)

    if args.subcommand == "run":
        run_command(args.target, args.params)

    elif args.subcommand == "cache":
        cache_command(
            args.cache_cmd,
            func_name=getattr(args, "func_name", None),
            module_name=getattr(args, "module_name", None),
            yes=getattr(args, "yes", False),
            by_func=getattr(args, "by_func", False),
        )

    elif args.subcommand == "init":
        init_command()

    else:
        parse_args(["--help"])
