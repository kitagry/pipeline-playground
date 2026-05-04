"""
Word-count pipeline example.

Run once → computes and caches everything:
    uv run python examples/word_count.py

Run again → all steps hit the cache (fast):
    uv run python examples/word_count.py

Run with a different stopwords list → only affected steps re-run:
    uv run python examples/word_count.py --stopwords "the,a,is,in"

Clear the cache and start fresh:
    uv run kart cache clear
"""
from __future__ import annotations

import argparse
import time
from collections import Counter

from kart import cached, cached_map, task
from kart.storage import LocalStorage

_storage = LocalStorage(".kart/cache/word_count")

# --- Data ---

CORPUS = [
    "the quick brown fox jumps over the lazy dog",
    "to be or not to be that is the question",
    "all that glitters is not gold",
    "the fox ran quickly over the hill and into the forest",
    "brevity is the soul of wit",
    "all the world is a stage and all the men and women merely players",
    "the lady doth protest too much methinks",
    "a rose by any other name would smell as sweet",
]


# --- Pipeline steps ---


@cached(storage=_storage)
def load_corpus() -> list[str]:
    # Simulates a slow data fetch (e.g. BigQuery, S3)
    time.sleep(0.5)
    return CORPUS


@cached(storage=_storage)
def tokenize(doc: str, stopwords: frozenset[str]) -> list[str]:
    # frozenset is hashable → works as a cache key
    return [w for w in doc.lower().split() if w not in stopwords]


@cached(storage=_storage)
def count_words(results: list[list[str]]) -> dict[str, int]:
    counter: Counter[str] = Counter()
    for tokens in results:
        counter.update(tokens)
    return dict(counter.most_common(20))


@task
def run(stopwords_str: str = "the,a,an,is,of,and,to,in,by,or") -> None:
    stopwords = frozenset(stopwords_str.split(","))

    docs = load_corpus()
    print(f"Loaded {len(docs)} documents")

    token_lists = cached_map(
        tokenize,
        docs,
        stopwords=stopwords,
        max_workers=4,
    )

    counts = count_words(token_lists)

    print("\nTop words:")
    for word, n in sorted(counts.items(), key=lambda x: -x[1])[:10]:
        print(f"  {word:20s} {n}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--stopwords",
        default="the,a,an,is,of,and,to,in,by,or",
        help="comma-separated stopwords",
    )
    args = parser.parse_args()
    run(stopwords_str=args.stopwords)
