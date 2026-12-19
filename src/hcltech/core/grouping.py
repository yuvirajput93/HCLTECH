"""Group matched tickets by *how they were fixed*, so the agent sees distinct answers.

Why: when many past tickets match equally well, cutting at "top 3" can hide the answer.
Grouping by resolution collapses repeats of one fix into a single card ("used in 7 tickets")
and puts genuinely different fixes side by side, which also surfaces inconsistent answers.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
from scipy.sparse import csr_matrix, spmatrix
from sklearn.feature_extraction.text import TfidfVectorizer

from hcltech.core.semantic import Embedder


class ResolutionIndex:
    """One L2-normalised vector per ticket resolution (embeddings in hybrid, TF-IDF otherwise).

    A ticket with no resolution notes gets a zero vector, so it never joins a group.
    """

    def __init__(self, matrix: np.ndarray | spmatrix | None) -> None:
        self._matrix = matrix

    @classmethod
    def lexical(cls, notes: Sequence[str]) -> ResolutionIndex:
        if not any(n.strip() for n in notes):
            return cls(None)
        vectorizer = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), sublinear_tf=True)
        try:
            return cls(vectorizer.fit_transform(notes).tocsr())
        except ValueError:  # stop words only
            return cls(None)

    @classmethod
    def semantic(
        cls, notes: Sequence[str], vectors: dict[str, np.ndarray], ids: Sequence[str], embedder: Embedder
    ) -> ResolutionIndex:
        """Embed resolutions not cached yet; `vectors` (by ticket_id) is updated in place."""
        missing = [(tid, n) for tid, n in zip(ids, notes, strict=True) if tid not in vectors]
        to_embed = [(tid, n) for tid, n in missing if n.strip()]
        if to_embed:
            embedded = embedder.embed([n for _, n in to_embed])
            vectors.update({tid: v for (tid, _), v in zip(to_embed, embedded, strict=True)})
        if not vectors and not ids:
            return cls(None)
        dim = next((v.shape[0] for v in vectors.values()), 0)
        if dim == 0:
            return cls(None)
        zero = np.zeros(dim, dtype=np.float32)
        return cls(np.vstack([vectors.get(tid, zero) for tid in ids]))

    def pairwise(self, rows: Sequence[int]) -> np.ndarray:
        """Cosine similarity between the resolutions of the given rows, (len, len)."""
        if self._matrix is None or not rows:
            return np.zeros((len(rows), len(rows)), dtype=np.float32)
        sub = self._matrix[list(rows)]
        sims = sub @ sub.T
        if isinstance(sims, (csr_matrix, spmatrix)):
            sims = sims.toarray()
        return np.asarray(sims, dtype=np.float32)


def group_by_resolution(
    ordered_rows: Sequence[int], index: ResolutionIndex, threshold: float
) -> list[list[int]]:
    """Greedy grouping in score order.

    Each candidate joins the first existing group whose representative (its best-scoring
    member) has a resolution at least `threshold` similar; otherwise it starts a new group.
    Groups come out in score order and members stay in score order.
    """
    same_fix = (index.pairwise(ordered_rows) >= threshold).tolist()  # plain lists: fast to loop
    groups: list[list[int]] = []  # positions into ordered_rows
    for pos in range(len(ordered_rows)):
        for group in groups:
            if same_fix[group[0]][pos]:
                group.append(pos)
                break
        else:
            groups.append([pos])
    return [[ordered_rows[p] for p in g] for g in groups]


EXACT_TIE = 1e-4  # scores are reported to 4 decimals: closer than this is "the same score"


def cut_with_ties(scores: Sequence[float], top_k: int, margin: float, cap: int, strong: float) -> int:
    """How many items to show. `scores` must be sorted best-first.

    Start at `top_k`, then keep going while the next item is tied with the last one shown,
    never past `cap`. Where the cut falls inside the Strong band, "tied" means within
    `margin`: a hidden Strong answer is the costly mistake. Among weaker Possible hints only
    exact ties extend the list; the rest is reported as "more available" instead.
    """
    n = min(top_k, len(scores))
    if n == 0:
        return 0
    last = scores[n - 1]
    tolerance = margin if last >= strong else EXACT_TIE
    while n < min(len(scores), cap) and scores[n] >= last - tolerance - 1e-9:
        n += 1
    return n
