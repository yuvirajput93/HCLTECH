"""The similarity engine: lexical + semantic scores, fusion, confidence bands, grouping
by resolution and a tie-aware cut-off.

The index is an immutable snapshot. Adding a resolved ticket builds a new snapshot and
swaps the reference under a lock, so concurrent searches never see a half-built index
(tests C-7, O-4).
"""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass

import numpy as np

from hcltech.config import Settings, Thresholds
from hcltech.core.grouping import ResolutionIndex, cut_with_ties, group_by_resolution
from hcltech.core.lexical import LexicalIndex
from hcltech.core.semantic import Embedder, rescale
from hcltech.core.text import lexical_document, query_text, semantic_document
from hcltech.schemas import RelatedTicket, SimilarResponse, SimilarResult, Ticket

log = logging.getLogger(__name__)

# Only the best-scoring candidates are grouped: keeps search fast at any index size.
MAX_CANDIDATES = 200


@dataclass(frozen=True)
class _Snapshot:
    tickets: tuple[Ticket, ...]
    lexical: LexicalIndex
    embeddings: np.ndarray | None  # (n, d), row i ↔ tickets[i]
    resolutions: ResolutionIndex  # row i ↔ tickets[i]


class SimilarityEngine:
    def __init__(self, settings: Settings, embedder: Embedder | None = None) -> None:
        self._settings = settings
        self._embedder = embedder if settings.mode == "hybrid" else None
        self._vectors: dict[str, np.ndarray] = {}  # cached ticket embeddings by ticket_id
        self._res_vectors: dict[str, np.ndarray] = {}  # cached resolution embeddings
        self._write_lock = threading.Lock()
        self._snapshot = self._build(())

    # ---- state -------------------------------------------------------------------
    @property
    def mode(self) -> str:
        """The mode actually running (hybrid falls back to lexical if no model)."""
        return "hybrid" if self._embedder is not None else "lexical"

    @property
    def thresholds(self) -> Thresholds:
        s = self._settings
        return s.hybrid_thresholds if self.mode == "hybrid" else s.lexical_thresholds

    @property
    def size(self) -> int:
        return len(self._snapshot.tickets)

    def contains(self, ticket_id: str) -> bool:
        return any(t.ticket_id == ticket_id for t in self._snapshot.tickets)

    # ---- indexing ----------------------------------------------------------------
    def index(self, tickets: list[Ticket]) -> None:
        """Replace the whole index. Only resolved tickets are searchable (A2, test D-2)."""
        resolved = tuple(t for t in tickets if t.is_resolved)
        with self._write_lock:
            self._snapshot = self._build(resolved)
        log.info("Indexed %d resolved tickets (%s mode)", len(resolved), self.mode)

    def add(self, ticket: Ticket) -> None:
        """Add (or replace) one resolved ticket; re-fits TF-IDF so new words join the vocabulary."""
        if not ticket.is_resolved:
            raise ValueError("only resolved tickets can be indexed")
        with self._write_lock:
            self._vectors.pop(ticket.ticket_id, None)
            self._res_vectors.pop(ticket.ticket_id, None)
            kept = tuple(t for t in self._snapshot.tickets if t.ticket_id != ticket.ticket_id)
            self._snapshot = self._build((*kept, ticket))

    def _build(self, tickets: tuple[Ticket, ...]) -> _Snapshot:
        lexical = LexicalIndex([lexical_document(t) for t in tickets])
        embeddings = None
        if self._embedder is not None and tickets:
            missing = [t for t in tickets if t.ticket_id not in self._vectors]
            if missing:
                vectors = self._embedder.embed([semantic_document(t) for t in missing])
                self._vectors.update({t.ticket_id: v for t, v in zip(missing, vectors, strict=True)})
            embeddings = np.vstack([self._vectors[t.ticket_id] for t in tickets])
        notes = [t.resolution_notes or "" for t in tickets]
        if self._embedder is not None and tickets:
            ids = [t.ticket_id for t in tickets]
            resolutions = ResolutionIndex.semantic(notes, self._res_vectors, ids, self._embedder)
        else:
            resolutions = ResolutionIndex.lexical(notes)
        return _Snapshot(tickets=tickets, lexical=lexical, embeddings=embeddings, resolutions=resolutions)

    @property
    def group_similarity(self) -> float:
        s = self._settings
        return s.group_similarity_hybrid if self.mode == "hybrid" else s.group_similarity_lexical

    # ---- search ------------------------------------------------------------------
    def search(self, subject: str, description: str, top_k: int) -> SimilarResponse:
        snap = self._snapshot  # one consistent view for the whole request
        thresholds = self.thresholds
        text = query_text(subject, description)

        query_vec = snap.lexical.encode(text)
        lexical = snap.lexical.scores(query_vec)
        semantic: np.ndarray | None = None
        if self._embedder is not None and snap.embeddings is not None:
            q = self._embedder.embed([text])[0]
            semantic = rescale(snap.embeddings @ q, self._settings.semantic_floor)
            w = self._settings.fusion_weight
            fused = w * semantic + (1.0 - w) * lexical
        else:
            fused = lexical

        candidates = np.flatnonzero(fused >= thresholds.possible)
        if len(candidates) > MAX_CANDIDATES:
            candidates = candidates[np.argpartition(-fused[candidates], MAX_CANDIDATES - 1)[:MAX_CANDIDATES]]
        # deterministic order: score, then newest, then ID (test E-8)
        ordered = sorted(
            (int(i) for i in candidates),
            key=lambda i: (
                -round(float(fused[i]), 6),
                -snap.tickets[i].created_at.toordinal(),
                snap.tickets[i].ticket_id,
            ),
        )

        # One card per distinct fix; then cut at top_k without splitting a tie (T-1..T-7).
        groups = group_by_resolution(ordered, snap.resolutions, self.group_similarity)
        group_scores = [round(float(fused[g[0]]), 6) for g in groups]
        shown = cut_with_ties(
            group_scores, top_k, self._settings.tie_margin, self._settings.max_results, thresholds.strong
        )

        results = [
            self._result(snap, group, fused, lexical, semantic, query_vec, thresholds)
            for group in groups[:shown]
        ]
        banner = "strong_match" if results and results[0].band == "strong" else "no_confident_match"
        return SimilarResponse(
            banner=banner,
            mode=self.mode,  # type: ignore[arg-type]
            thresholds={"strong": thresholds.strong, "possible": thresholds.possible},
            results=results,
            tie_extended=shown > top_k,
            more_available=len(groups) - shown,
        )

    @staticmethod
    def _result(snap, group, fused, lexical, semantic, query_vec, thresholds) -> SimilarResult:
        i = group[0]  # the best-scoring ticket represents the fix
        t = snap.tickets[i]
        score = float(fused[i])
        return SimilarResult(
            ticket_id=t.ticket_id,
            subject=t.subject,
            description=t.description,
            category=t.category,
            resolution_notes=t.resolution_notes,
            tags=t.tags,
            created_at=t.created_at,
            score=round(score, 4),
            lexical=round(float(lexical[i]), 4),
            semantic=None if semantic is None else round(float(semantic[i]), 4),
            band="strong" if score >= thresholds.strong else "possible",
            matched_terms=snap.lexical.matched_terms(query_vec, i),
            group_size=len(group),
            same_fix_tickets=[
                RelatedTicket(
                    ticket_id=snap.tickets[j].ticket_id,
                    subject=snap.tickets[j].subject,
                    score=round(float(fused[j]), 4),
                    created_at=snap.tickets[j].created_at,
                )
                for j in group[1:]
            ],
        )
