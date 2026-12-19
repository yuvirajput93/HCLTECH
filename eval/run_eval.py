"""Retrieval evaluation: starter scorer vs TF-IDF vs hybrid, plus a parameter sweep.

Usage:  uv run python eval/run_eval.py            # report with the current settings
        uv run python eval/run_eval.py --sweep    # also search floor / weight / thresholds

Metrics (on the labelled queries in eval/labels.json):
  Recall@3      share of answerable queries with a correct ticket among the shown top 3
  MRR           mean reciprocal rank of the first correct ticket (0 if not shown)
  Strong hits   queries labelled strong=true whose #1 is correct AND in the Strong band
  No-match acc  "no match" queries that correctly get the "No confident match" banner
  False strong  queries whose #1 is in the Strong band but is not a correct ticket
"""

from __future__ import annotations

import argparse
import itertools
import json
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "eval"))

import starter_scorer  # noqa: E402

from hcltech.config import Settings  # noqa: E402
from hcltech.core.lexical import LexicalIndex  # noqa: E402
from hcltech.core.loader import load_tickets  # noqa: E402
from hcltech.core.semantic import load_embedder, rescale  # noqa: E402
from hcltech.core.text import lexical_document, query_text, semantic_document  # noqa: E402


@dataclass
class Report:
    name: str
    recall3: float
    mrr: float
    strong_hits: str
    no_match: str
    false_strong: int
    margin: float  # weakest true Strong top score minus best no-match top score
    misses: list[str]


def evaluate(name, scores, ids, queries, strong=None, possible=None) -> Report:
    """scores: (Q, N). strong/possible None = no thresholds (always show top 3)."""
    rr, hit3, strong_ok, strong_n, nm_ok, nm_n, false_strong = [], [], 0, 0, 0, 0, 0
    pos_tops, neg_tops, misses = [], [], []
    for q, row in zip(queries, scores, strict=True):
        order = sorted(range(len(ids)), key=lambda i: -row[i])
        shown = [i for i in order if possible is None or row[i] >= possible][:3]
        top_strong = bool(shown) and strong is not None and row[shown[0]] >= strong
        expected = set(q["expected"])
        if expected:
            ranks = [r for r, i in enumerate(shown, 1) if ids[i] in expected]
            rr.append(1 / ranks[0] if ranks else 0.0)
            hit3.append(1.0 if ranks else 0.0)
            if not ranks:
                misses.append(q["id"])
            if q["strong"]:
                pos_tops.append(float(row[order[0]]))
                strong_n += 1
                strong_ok += int(top_strong and ids[shown[0]] in expected)
        else:
            nm_n += 1
            neg_tops.append(float(row[order[0]]))
            nm_ok += int(not top_strong) if strong is not None else 0
        if top_strong and ids[shown[0]] not in expected:
            false_strong += 1
    return Report(
        name,
        float(np.mean(hit3)),
        float(np.mean(rr)),
        f"{strong_ok}/{strong_n}" if strong is not None else "n/a",
        f"{nm_ok}/{nm_n}" if strong is not None else "n/a (always top 3)",
        false_strong,
        min(pos_tops, default=0.0) - max(neg_tops, default=0.0),
        misses,
    )


def print_table(reports: list[Report]) -> None:
    print(
        f"{'Scorer':<34} {'Recall@3':>8} {'MRR':>6} {'Strong hits':>11} {'No-match acc':>19} {'False strong':>12} {'Margin':>7}  Misses"
    )
    for r in reports:
        print(
            f"{r.name:<34} {r.recall3:>8.2f} {r.mrr:>6.2f} {r.strong_hits:>11} {r.no_match:>19} {r.false_strong:>12} {r.margin:>7.2f}  {', '.join(r.misses) or '-'}"
        )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sweep", action="store_true", help="grid-search hybrid parameters")
    args = parser.parse_args()

    settings = Settings.from_env()
    tickets = [t for t in load_tickets(settings.tickets_path) if t.is_resolved]
    ids = [t.ticket_id for t in tickets]
    queries = json.loads((ROOT / "eval" / "labels.json").read_text(encoding="utf-8"))["queries"]
    texts = [query_text(q["subject"], q["description"]) for q in queries]

    # Starter scorer (no thresholds: it has no "no match" concept).
    raw = [t.model_dump() for t in tickets]
    starter = np.zeros((len(queries), len(ids)))
    for qi, text in enumerate(texts):
        tokens = starter_scorer.normalize_text(text)
        for ti, t in enumerate(raw):
            doc = starter_scorer.normalize_text(t["subject"] + " " + t["description"])
            starter[qi, ti] = starter_scorer.keyword_overlap_score(tokens, doc)

    lex_index = LexicalIndex([lexical_document(t) for t in tickets])
    lexical = np.vstack([lex_index.scores(lex_index.encode(t)) for t in texts])

    embedder = load_embedder(settings.model_name, settings.model_cache_dir)
    if embedder is None:
        sys.exit("Embedding model unavailable: cannot evaluate hybrid mode.")
    cosine = embedder.embed(texts) @ embedder.embed([semantic_document(t) for t in tickets]).T

    def hybrid(floor: float, w: float) -> np.ndarray:
        return w * rescale(cosine, floor) + (1 - w) * lexical

    lt, ht = settings.lexical_thresholds, settings.hybrid_thresholds
    f, w = settings.semantic_floor, settings.fusion_weight
    print(f"{len(queries)} labelled queries, {len(ids)} resolved tickets\n")
    print_table(
        [
            evaluate("Starter keyword overlap", starter, ids, queries),
            evaluate(
                f"TF-IDF (S>={lt.strong}, P>={lt.possible})", lexical, ids, queries, lt.strong, lt.possible
            ),
            evaluate("Embeddings only (raw cosine, top 3)", cosine, ids, queries),
            evaluate(
                f"Hybrid (f={f}, w={w}, S>={ht.strong}, P>={ht.possible})",
                hybrid(f, w),
                ids,
                queries,
                ht.strong,
                ht.possible,
            ),
        ]
    )

    if not args.sweep:
        return

    # Constraints: every no-match query stays below Strong, no false Strong anywhere.
    # Rank by Recall@3, Strong hits, margin, MRR, then a higher possible threshold (less noise).
    best = []
    for floor, weight, strong, possible in itertools.product(
        (0.5, 0.55, 0.6, 0.65),
        (0.3, 0.4, 0.5, 0.6, 0.7),
        (0.30, 0.35, 0.40, 0.45, 0.50),
        (0.08, 0.10, 0.12, 0.15),
    ):
        r = evaluate("", hybrid(floor, weight), ids, queries, strong, possible)
        nm_ok, nm_n = map(int, r.no_match.split("/"))
        if nm_ok != nm_n or r.false_strong:
            continue
        hits = int(r.strong_hits.split("/")[0])
        best.append(
            ((r.recall3, hits, round(r.margin, 3), r.mrr, possible), (floor, weight, strong, possible), r)
        )
    best.sort(key=lambda x: x[0], reverse=True)
    print("\nTop hybrid settings that keep every no-match query below Strong (floor, w, strong, possible):")
    for _, params, r in best[:8]:
        print(
            f"  {params}: Recall@3={r.recall3:.2f} MRR={r.mrr:.2f} strong={r.strong_hits} margin={r.margin:.2f}"
        )


if __name__ == "__main__":
    main()
