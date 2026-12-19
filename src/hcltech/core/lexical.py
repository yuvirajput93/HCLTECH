"""TF-IDF keyword index: catches exact technical terms and explains why a ticket matched."""

from __future__ import annotations

import numpy as np
from scipy.sparse import csr_matrix
from sklearn.feature_extraction.text import TfidfVectorizer

MAX_MATCHED_TERMS = 5


def _vectorizer() -> TfidfVectorizer:
    return TfidfVectorizer(
        stop_words="english",
        ngram_range=(1, 2),
        sublinear_tf=True,
        strip_accents="unicode",
        lowercase=True,
    )


class LexicalIndex:
    """Immutable TF-IDF index over a fixed list of documents."""

    def __init__(self, documents: list[str]) -> None:
        self.size = len(documents)
        self._vectorizer: TfidfVectorizer | None = None
        self._matrix: csr_matrix | None = None
        if not documents:
            return  # empty history (test D-6)
        vectorizer = _vectorizer()
        try:
            self._matrix = vectorizer.fit_transform(documents).tocsr()
        except ValueError:  # every document was stop words only: empty vocabulary
            return
        self._vectorizer = vectorizer
        self._features = vectorizer.get_feature_names_out()

    def encode(self, query: str) -> csr_matrix | None:
        if self._vectorizer is None:
            return None
        return self._vectorizer.transform([query]).tocsr()

    def scores(self, query_vec: csr_matrix | None) -> np.ndarray:
        """Cosine similarity of the query against every document (rows are L2-normalised)."""
        if query_vec is None or self._matrix is None or query_vec.nnz == 0:
            return np.zeros(self.size, dtype=np.float32)
        return np.asarray((self._matrix @ query_vec.T).toarray()).ravel().astype(np.float32)

    def matched_terms(self, query_vec: csr_matrix | None, row: int) -> list[str]:
        """Terms present in both the query and document `row`, strongest contribution first."""
        if query_vec is None or self._matrix is None or query_vec.nnz == 0:
            return []
        doc = self._matrix.getrow(row)
        q = dict(zip(query_vec.indices, query_vec.data, strict=True))
        shared = [(q[i] * w, i) for i, w in zip(doc.indices, doc.data, strict=True) if i in q]
        shared.sort(reverse=True)
        terms: list[str] = []
        for _, idx in shared:
            term = str(self._features[idx])
            # skip a unigram already covered by a chosen bigram, and vice versa
            if any(term in t.split() or t in term.split() for t in terms):
                continue
            terms.append(term)
            if len(terms) == MAX_MATCHED_TERMS:
                break
        return terms
