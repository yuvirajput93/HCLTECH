from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from hcltech.app import create_app
from hcltech.config import Settings
from hcltech.core.semantic import load_embedder

DATA = Path(__file__).resolve().parents[1] / "data"


def examples() -> dict[str, dict]:
    raw = json.loads((DATA / "new_tickets_example.json").read_text(encoding="utf-8"))["new_tickets"]
    return {t["ticket_id"]: {"subject": t["subject"], "description": t["description"]} for t in raw}


@pytest.fixture
def nt() -> dict[str, dict]:
    return examples()


@pytest.fixture
def client() -> TestClient:
    """Lexical mode: fast and deterministic. A fresh app (empty session) per test."""
    return TestClient(create_app(Settings(mode="lexical")))


@pytest.fixture(scope="session")
def embedder():
    s = Settings()
    model = load_embedder(s.model_name, s.model_cache_dir)
    if model is None:
        pytest.skip("embedding model not available")
    return model


@pytest.fixture
def hybrid_client(embedder) -> TestClient:
    return TestClient(create_app(Settings(mode="hybrid"), embedder=embedder))


def make_client(tmp_path: Path, records, mode: str = "lexical", embedder=None) -> TestClient:
    path = tmp_path / "tickets.json"
    path.write_text(json.dumps(records), encoding="utf-8")
    settings = Settings(mode=mode, tickets_path=path)  # type: ignore[arg-type]
    return TestClient(create_app(settings, embedder=embedder))
