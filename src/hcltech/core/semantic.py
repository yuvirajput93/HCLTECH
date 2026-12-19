"""Self-hosted sentence embeddings (fastembed / ONNX): catches paraphrases keywords miss."""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Protocol

import numpy as np

log = logging.getLogger(__name__)


class Embedder(Protocol):
    def embed(self, texts: list[str]) -> np.ndarray:
        """Return an (n, d) float32 matrix of L2-normalised vectors."""
        ...


def _normalise(matrix: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return (matrix / norms).astype(np.float32)


class FastEmbedder:
    """Wraps fastembed's TextEmbedding. Raises on construction if the model can't load."""

    def __init__(self, model_name: str, cache_dir: Path) -> None:
        os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
        from fastembed import TextEmbedding  # imported lazily: lexical mode never needs it

        self._model = TextEmbedding(model_name=model_name, cache_dir=str(cache_dir))
        self.model_name = model_name

    def embed(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, 0), dtype=np.float32)
        return _normalise(np.asarray(list(self._model.embed(texts)), dtype=np.float32))


def load_embedder(model_name: str, cache_dir: Path) -> Embedder | None:
    """Try to load the model; on any failure log a warning and return None (test O-2)."""
    try:
        embedder = FastEmbedder(model_name, cache_dir)
        embedder.embed(["warm-up"])
    except Exception as exc:  # noqa: BLE001 - any failure means "fall back to lexical"
        log.warning("Embedding model %s unavailable (%s): falling back to lexical mode", model_name, exc)
        return None
    log.info("Embedding model %s loaded", model_name)
    return embedder


def rescale(cosine: np.ndarray, floor: float) -> np.ndarray:
    """Map raw cosine [floor, 1] → [0, 1]; anything at or below the floor becomes 0."""
    if floor >= 1:
        return np.zeros_like(cosine)
    return np.clip((cosine - floor) / (1.0 - floor), 0.0, 1.0)
