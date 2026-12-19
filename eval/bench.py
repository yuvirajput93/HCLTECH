"""Scale check (README test O-3): search latency and memory with N synthetic tickets.

Usage:  uv run python eval/bench.py [N]      (default 50,000)

Synthetic tickets are the 40 real ones recombined (subject of one + description of
another + a random suffix). Embedding 50k texts on a laptop CPU takes minutes, so the
corpus vectors are random unit vectors by default: search cost depends only on the
matrix shape, not the values. Pass --real-embeddings to embed the corpus for real.
The query is always embedded with the real model, as in production.
"""

from __future__ import annotations

import argparse
import random
import statistics
import sys
import time
import tracemalloc
from datetime import date
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from hcltech.config import Settings  # noqa: E402
from hcltech.core.engine import SimilarityEngine  # noqa: E402
from hcltech.core.loader import load_tickets  # noqa: E402
from hcltech.core.semantic import load_embedder  # noqa: E402
from hcltech.schemas import Ticket  # noqa: E402


class RandomCorpusEmbedder:
    """Real model for queries (1 text); random unit vectors for bulk corpus embedding."""

    def __init__(self, real) -> None:
        self._real = real
        self._rng = np.random.default_rng(0)

    def embed(self, texts):
        if len(texts) == 1:
            return self._real.embed(texts)
        m = self._rng.standard_normal((len(texts), 384)).astype(np.float32)
        return m / np.linalg.norm(m, axis=1, keepdims=True)


def synthetic(base: list[Ticket], n: int) -> list[Ticket]:
    rng = random.Random(0)
    words = " ".join(t.description for t in base).split()
    out = []
    for i in range(n):
        a, b = rng.choice(base), rng.choice(base)
        out.append(
            Ticket(
                ticket_id=f"S-{i:06d}",
                subject=a.subject,
                created_at=date(2025, 1, 1),
                description=f"{b.description} {' '.join(rng.sample(words, 6))}",
                resolution_notes=a.resolution_notes,
                tags=a.tags,
                category=a.category,
            )
        )
    return out


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("n", nargs="?", type=int, default=50_000)
    p.add_argument("--real-embeddings", action="store_true")
    args = p.parse_args()

    settings = Settings(mode="hybrid")
    real = load_embedder(settings.model_name, settings.model_cache_dir)
    if real is None:
        sys.exit("Embedding model unavailable")
    embedder = real if args.real_embeddings else RandomCorpusEmbedder(real)
    tickets = synthetic(load_tickets(settings.tickets_path), args.n)

    tracemalloc.start()
    t0 = time.perf_counter()
    engine = SimilarityEngine(settings, embedder)
    engine.index(tickets)
    build_s = time.perf_counter() - t0
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    queries = [
        "Getting charged twice this month",
        "Chart shows nothing for the revenue tab",
        "Snowflake integration failing with connection error",
        "SSO login blank page",
    ]
    for q in queries:  # warm-up
        engine.search(q, "", 3)
    times = []
    for i in range(100):
        t = time.perf_counter()
        engine.search(queries[i % len(queries)], "", 3)
        times.append((time.perf_counter() - t) * 1000)
    times.sort()
    print(f"{args.n:,} tickets ({'real' if args.real_embeddings else 'random'} corpus vectors)")
    print(f"  index build: {build_s:.1f} s, peak Python memory during build: {peak / 1e6:.0f} MB")
    print(f"  search: p50 {statistics.median(times):.1f} ms, p95 {times[94]:.1f} ms, max {times[-1]:.1f} ms")


if __name__ == "__main__":
    main()
