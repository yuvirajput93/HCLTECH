"""The three demo scenarios from README.md (A, B, C), in both modes where it matters."""

from __future__ import annotations

import pytest

SNOWFLAKE_FIX = "Snowflake network policy blocked our egress IPs; customer allow-listed them"


def similar(client, **body):
    r = client.post("/api/similar", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def top_id(result) -> str | None:
    return result["results"][0]["ticket_id"] if result["results"] else None


# ---- Scenario A: a similar ticket already exists ------------------------------------
@pytest.mark.parametrize(
    ("example", "expected"),
    [("NT-3", "T-1303"), ("NT-2", "T-1201"), ("NT-1", "T-1001")],
)
def test_a_existing_ticket_is_a_strong_match(client, nt, example, expected):
    r = client.post("/api/tickets", json=nt[example])
    assert r.status_code == 201
    body = r.json()
    assert body["ticket"]["status"] == "open"
    assert body["similar"]["banner"] == "strong_match"
    first = body["similar"]["results"][0]
    assert first["ticket_id"] == expected
    assert first["band"] == "strong"
    assert first["resolution_notes"]  # the fix is returned with the match


def test_a3_exact_repeat_scores_high(client):
    t = client.get("/api/tickets/T-1303").json()
    res = similar(client, subject=t["subject"], description=t["description"])
    assert top_id(res) == "T-1303"
    assert res["results"][0]["score"] >= 0.85


def test_a5_search_exact_terms(client):
    res = similar(client, subject="SAML login blank")
    assert top_id(res) == "T-1002"
    assert "saml" in res["results"][0]["matched_terms"]
    assert client.get("/healthz").json()["created_tickets"] == 0  # search saves nothing


def test_r3_exact_technical_token(client):
    assert top_id(similar(client, subject="429 errors from API")) == "T-1702"


# ---- Scenario B: no good match -------------------------------------------------------
def test_b1_snowflake_is_no_confident_match(client, nt):
    body = client.post("/api/tickets", json=nt["NT-4"]).json()["similar"]
    assert body["banner"] == "no_confident_match"
    assert body["results"], "loosely related tickets are still shown"
    assert all(r["band"] == "possible" for r in body["results"])
    assert {r["ticket_id"] for r in body["results"]} <= {"T-1105", "T-1102", "T-1101"}


@pytest.mark.parametrize("text", ["what's the weather in Delhi", "the a is it"])
def test_b2_b3_off_topic_and_stop_words(client, text):
    res = similar(client, subject=text)
    assert res["banner"] == "no_confident_match"
    assert res["results"] == []


# ---- Scenario C: resolve, then the next similar ticket finds it -----------------------
def run_learning_loop(client, nt):
    created = client.post("/api/tickets", json=nt["NT-4"]).json()["ticket"]
    before = client.get("/healthz").json()["index_size"]
    r = client.post(f"/api/tickets/{created['ticket_id']}/resolve", json={"resolution_notes": SNOWFLAKE_FIX})
    assert r.status_code == 200
    assert r.json()["ticket"]["status"] == "resolved"
    assert r.json()["index_size"] == before + 1
    follow_up = client.post(
        "/api/tickets", json={"subject": "Snowflake sync keeps failing with a connection error"}
    ).json()["similar"]
    assert follow_up["banner"] == "strong_match"
    assert follow_up["results"][0]["ticket_id"] == created["ticket_id"]
    assert follow_up["results"][0]["resolution_notes"] == SNOWFLAKE_FIX


def test_c_learning_loop_lexical(client, nt):
    run_learning_loop(client, nt)


# ---- Hybrid mode ---------------------------------------------------------------------
@pytest.mark.parametrize(
    ("example", "expected"), [("NT-1", "T-1001"), ("NT-2", "T-1201"), ("NT-3", "T-1303")]
)
def test_hybrid_strong_matches(hybrid_client, nt, example, expected):
    res = similar(hybrid_client, **nt[example])
    assert res["mode"] == "hybrid"
    assert res["banner"] == "strong_match"
    assert top_id(res) == expected


def test_hybrid_paraphrase_beats_lexical(client, hybrid_client, nt):
    lexical = similar(client, **nt["NT-2"])["results"][0]
    hybrid = similar(hybrid_client, **nt["NT-2"])["results"][0]
    assert lexical["ticket_id"] == hybrid["ticket_id"] == "T-1201"
    assert hybrid["score"] > lexical["score"]


def test_hybrid_paraphrase_keywords_miss(client, hybrid_client):
    """P-04: no shared keywords with T-1005, only the meaning matches."""
    q = {
        "subject": "App keeps logging me out",
        "description": "I get signed out every few minutes while I'm still working.",
    }
    assert "T-1005" in {r["ticket_id"] for r in similar(hybrid_client, **q)["results"]}


@pytest.mark.parametrize("text", ["what's the weather in Delhi", "the a is it"])
def test_hybrid_no_match_cases(hybrid_client, nt, text):
    assert similar(hybrid_client, subject=text)["banner"] == "no_confident_match"
    assert similar(hybrid_client, **nt["NT-4"])["banner"] == "no_confident_match"


def test_c_learning_loop_hybrid(hybrid_client, nt):
    run_learning_loop(hybrid_client, nt)
