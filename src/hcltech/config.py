"""Runtime settings, read once from environment variables.

Every tunable number of the similarity engine lives here so it can be changed in
the hosting environment without a code change (see SOLUTION_DESIGN.md §3.1).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

Mode = Literal["hybrid", "lexical"]

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    return float(raw) if raw not in (None, "") else default


def _env_path(name: str, default: Path) -> Path:
    raw = os.getenv(name)
    return Path(raw) if raw else default


@dataclass(frozen=True)
class Thresholds:
    strong: float
    possible: float


@dataclass(frozen=True)
class Settings:
    mode: Mode = "hybrid"
    tickets_path: Path = PROJECT_ROOT / "data" / "tickets.json"
    examples_path: Path = PROJECT_ROOT / "data" / "new_tickets_example.json"
    static_dir: Path = PROJECT_ROOT / "frontend" / "dist"
    model_name: str = "BAAI/bge-small-en-v1.5"
    model_cache_dir: Path = PROJECT_ROOT / ".cache" / "fastembed"
    # Semantic cosine scores are compressed (unrelated text ~0.5-0.6), so they are
    # rescaled with this floor before fusion: sem = clip((cos - floor) / (1 - floor)).
    semantic_floor: float = 0.6
    # fused = w * semantic + (1 - w) * lexical
    fusion_weight: float = 0.5
    lexical_thresholds: Thresholds = field(default_factory=lambda: Thresholds(0.35, 0.15))
    hybrid_thresholds: Thresholds = field(default_factory=lambda: Thresholds(0.40, 0.15))
    # Ties at the cut-off: results within this margin of the last shown one are shown too,
    # so an answer is never hidden by an arbitrary cut (up to max_results).
    tie_margin: float = 0.02
    max_results: int = 10
    # Two matched tickets whose resolutions are at least this similar are one "fix" and are
    # shown as one card ("used in N tickets"). Calibrated on the 40 real resolutions: different
    # fixes reach 0.80 (embeddings) / 0.15 (TF-IDF); rewordings of one fix score 0.90+ / 0.29+.
    group_similarity_hybrid: float = 0.85
    group_similarity_lexical: float = 0.25

    @classmethod
    def from_env(cls) -> Settings:
        mode = os.getenv("SIMILARITY_MODE", "hybrid").strip().lower()
        if mode not in ("hybrid", "lexical"):
            raise ValueError(f"SIMILARITY_MODE must be 'hybrid' or 'lexical', got {mode!r}")
        base = cls()
        return cls(
            mode=mode,  # type: ignore[arg-type]
            tickets_path=_env_path("TICKETS_PATH", base.tickets_path),
            examples_path=_env_path("EXAMPLES_PATH", base.examples_path),
            static_dir=_env_path("STATIC_DIR", base.static_dir),
            model_name=os.getenv("EMBEDDING_MODEL", base.model_name),
            model_cache_dir=_env_path("MODEL_CACHE_DIR", base.model_cache_dir),
            semantic_floor=_env_float("SEMANTIC_FLOOR", base.semantic_floor),
            fusion_weight=_env_float("FUSION_WEIGHT", base.fusion_weight),
            lexical_thresholds=Thresholds(
                _env_float("LEXICAL_STRONG", base.lexical_thresholds.strong),
                _env_float("LEXICAL_POSSIBLE", base.lexical_thresholds.possible),
            ),
            hybrid_thresholds=Thresholds(
                _env_float("HYBRID_STRONG", base.hybrid_thresholds.strong),
                _env_float("HYBRID_POSSIBLE", base.hybrid_thresholds.possible),
            ),
            tie_margin=_env_float("TIE_MARGIN", base.tie_margin),
            group_similarity_hybrid=_env_float("GROUP_SIMILARITY_HYBRID", base.group_similarity_hybrid),
            group_similarity_lexical=_env_float("GROUP_SIMILARITY_LEXICAL", base.group_similarity_lexical),
        )
