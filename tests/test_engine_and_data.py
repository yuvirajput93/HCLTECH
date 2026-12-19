"""Engine internals and data loading (README checklist D-*, E-8, O-1, O-2)."""

from __future__ import annotations

from datetime import date

import numpy as np

from hcltech.config import Settings
from hcltech.core.engine import SimilarityEngine
from hcltech.core.loader import parse_tickets
from hcltech.core.semantic import rescale
from hcltech.schemas import Ticket
from tests.conftest import make_client


def ticket(tid, subject, created="2025-01-01", status="resolved", **kw):
    return {
        "ticket_id": tid,
        "subject": subject,
        "description": kw.pop("description", ""),
        "resolution_notes": "fix",
        "tags": kw.pop("tags", []),
        "created_at": created,
        "status": status,
        **kw,
    }


# ---- data loading --------------------------------------------------------------------
def test_d1_invalid_records_are_skipped():
    records = [
        ticket("T-1", "Good ticket"),
        {"ticket_id": "T-2", "subject": "no date"},
        ticket("T-3", "bad date", created="not-a-date"),
        ticket("T-4", "", description=""),  # no text at all
        "not even an object",
    ]
    assert [t.ticket_id for t in parse_tickets({"tickets": records})] == ["T-1"]


def test_d2_unresolved_not_indexed(tmp_path):
    c = make_client(tmp_path, [ticket("T-1", "charged twice"), ticket("T-2", "charged twice", status="open")])
    assert c.get("/healthz").json()["index_size"] == 1
    ids = [
        r["ticket_id"] for r in c.post("/api/similar", json={"subject": "charged twice"}).json()["results"]
    ]
    assert ids == ["T-1"]


def test_d3_missing_tags_is_empty():
    rec = ticket("T-1", "x")
    rec["tags"] = None
    assert parse_tickets([rec])[0].tags == []


def test_d4_duplicate_id_last_wins():
    tickets = parse_tickets([ticket("T-1", "first"), ticket("T-1", "second")])
    assert len(tickets) == 1 and tickets[0].subject == "second"


def test_d5_list_root_is_accepted(tmp_path):
    c = make_client(tmp_path, [ticket("T-1", "charged twice")])
    assert c.get("/healthz").json()["index_size"] == 1


def test_d6_empty_history(tmp_path):
    c = make_client(tmp_path, [])
    res = c.post("/api/similar", json={"subject": "charged twice"}).json()
    assert res["banner"] == "no_confident_match" and res["results"] == []
    created = c.post("/api/tickets", json={"subject": "Snowflake down"}).json()["ticket"]
    assert (
        c.post(f"/api/tickets/{created['ticket_id']}/resolve", json={"resolution_notes": "x"}).status_code
        == 200
    )
    assert (
        c.post("/api/similar", json={"subject": "Snowflake down"}).json()["results"][0]["ticket_id"]
        == "N-0001"
    )


def test_stop_word_only_history_does_not_crash(tmp_path):
    c = make_client(tmp_path, [ticket("T-1", "the a is it")])
    assert c.post("/api/similar", json={"subject": "the"}).json()["results"] == []


def test_missing_ticket_file_starts_empty(tmp_path):
    from fastapi.testclient import TestClient

    from hcltech.app import create_app

    c = TestClient(create_app(Settings(mode="lexical", tickets_path=tmp_path / "nope.json")))
    assert c.get("/healthz").json()["index_size"] == 0


# ---- engine --------------------------------------------------------------------------
def test_e8_ties_broken_by_newest_then_id():
    engine = SimilarityEngine(Settings(mode="lexical"))
    fixes = {
        "T-B": "Refunded the duplicate card payment.",
        "T-A": "Cleared the stale browser cache.",
        "T-C": "Rotated the webhook signing secret.",
    }  # distinct fixes, so no grouping
    tickets = [
        Ticket.model_validate(ticket(tid, "charged twice", created=d, resolution_notes=fixes[tid]))
        for tid, d in [("T-B", "2025-01-01"), ("T-A", "2025-01-01"), ("T-C", "2025-06-01")]
    ]
    engine.index(tickets)
    res = engine.search("charged twice", "", 3)
    assert [r.ticket_id for r in res.results] == ["T-C", "T-A", "T-B"]


def test_add_rejects_open_ticket():
    engine = SimilarityEngine(Settings(mode="lexical"))
    t = Ticket(ticket_id="N-1", subject="x", created_at=date.today(), status="open", source="created")
    try:
        engine.add(t)
    except ValueError:
        return
    raise AssertionError("open ticket was indexed")


def test_o1_lexical_mode_ignores_embedder():
    class Boom:
        def embed(self, texts):
            raise AssertionError("embedder must not be called in lexical mode")

    engine = SimilarityEngine(Settings(mode="lexical"), embedder=Boom())
    assert engine.mode == "lexical"


def test_o2_model_failure_falls_back_to_lexical(tmp_path):
    from fastapi.testclient import TestClient

    from hcltech.app import create_app

    settings = Settings(mode="hybrid", model_name="no-such/model", model_cache_dir=tmp_path)
    h = TestClient(create_app(settings)).get("/healthz").json()
    assert h["requested_mode"] == "hybrid" and h["mode"] == "lexical"


def test_rescale():
    out = rescale(np.array([0.3, 0.6, 0.8, 1.0]), 0.6)
    assert np.allclose(out, [0.0, 0.0, 0.5, 1.0])
