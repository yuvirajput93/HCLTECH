"""API contract, validation and edge cases (README checklist C-*, E-*, R-4)."""

from __future__ import annotations

import concurrent.futures

import pytest

NOTES = {"resolution_notes": "Did the thing."}


def create(client, subject="Getting charged twice this month", description=""):
    r = client.post("/api/tickets", json={"subject": subject, "description": description})
    assert r.status_code == 201, r.text
    return r.json()["ticket"]


# ---- create / list / get / resolve ---------------------------------------------------
def test_c1_create_returns_id_and_similar(client):
    r = client.post("/api/tickets", json={"subject": "Getting charged twice"})
    assert r.status_code == 201
    body = r.json()
    assert body["ticket"]["ticket_id"] == "N-0001"
    assert body["ticket"]["status"] == "open"
    assert body["ticket"]["category"] is None and body["ticket"]["tags"] == []
    assert "similar" in body and "banner" in body["similar"]
    assert create(client)["ticket_id"] == "N-0002"


def test_c2_c3_open_tickets_are_never_matched(client):
    a = create(client, "Unicorn dashboard sparkles wrongly")
    b = create(client, "Unicorn dashboard sparkles wrongly")
    assert a["ticket_id"] != b["ticket_id"]
    res = client.post("/api/similar", json={"subject": "Unicorn dashboard sparkles wrongly"}).json()
    assert not {r["ticket_id"] for r in res["results"]} & {a["ticket_id"], b["ticket_id"]}


def test_list_and_get(client):
    t = create(client)
    assert [x["ticket_id"] for x in client.get("/api/tickets?status=open").json()] == [t["ticket_id"]]
    assert client.get("/api/tickets?status=resolved").json() == []
    assert client.get(f"/api/tickets/{t['ticket_id']}").json()["subject"] == t["subject"]
    assert client.get("/api/tickets/T-1001").json()["status"] == "resolved"
    assert client.get("/api/tickets?status=bogus").status_code == 422


def test_resolve_moves_ticket_to_resolved(client):
    t = create(client)
    r = client.post(
        f"/api/tickets/{t['ticket_id']}/resolve", json={**NOTES, "tags": [" Billing ", "billing"]}
    )
    assert r.status_code == 200
    assert r.json()["ticket"]["tags"] == ["billing"]  # trimmed, lower-cased, de-duplicated
    assert client.get("/api/tickets?status=open").json() == []


@pytest.mark.parametrize("notes", ["", "   "])
def test_c4_resolve_requires_notes(client, notes):
    t = create(client)
    assert (
        client.post(f"/api/tickets/{t['ticket_id']}/resolve", json={"resolution_notes": notes}).status_code
        == 422
    )


def test_c5_resolve_twice_or_historical_is_conflict(client):
    t = create(client)
    assert client.post(f"/api/tickets/{t['ticket_id']}/resolve", json=NOTES).status_code == 200
    assert client.post(f"/api/tickets/{t['ticket_id']}/resolve", json=NOTES).status_code == 409
    assert client.post("/api/tickets/T-1001/resolve", json=NOTES).status_code == 409


def test_c6_resolve_unknown_is_404(client):
    assert client.post("/api/tickets/N-9999/resolve", json=NOTES).status_code == 404


def test_c7_concurrent_search_and_resolve(client):
    ids = [create(client, f"Snowflake connector broken {i}")["ticket_id"] for i in range(5)]

    def search(_):
        return client.post("/api/similar", json={"subject": "charged twice"}).status_code

    def resolve(tid):
        return client.post(f"/api/tickets/{tid}/resolve", json=NOTES).status_code

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        searches = [pool.submit(search, i) for i in range(20)]  # also covers O-4
        resolves = [pool.submit(resolve, tid) for tid in ids]
        assert {f.result() for f in searches} == {200}
        assert {f.result() for f in resolves} == {200}
    assert client.get("/healthz").json()["index_size"] == 45


# ---- validation & edge cases ---------------------------------------------------------
@pytest.mark.parametrize(
    "body", [{}, {"subject": "", "description": ""}, {"subject": "   ", "description": "\n"}]
)
def test_e1_empty_input_is_422(client, body):
    for path in ("/api/similar", "/api/tickets"):
        r = client.post(path, json=body)
        assert r.status_code == 422
        assert "subject or a description" in r.text


@pytest.mark.parametrize("body", [{"subject": "charged twice"}, {"description": "charged twice on my card"}])
def test_e2_one_field_is_enough(client, body):
    res = client.post("/api/similar", json=body).json()
    assert res["results"][0]["ticket_id"] == "T-1303"


def test_e3_long_input_is_truncated(client):
    r = client.post("/api/tickets", json={"subject": "charged twice", "description": "x " * 20000})
    assert r.status_code == 201
    assert len(r.json()["ticket"]["description"]) == 5000


def test_e4_html_is_stored_as_plain_text(client):
    t = create(client, "<script>alert(1)</script> charged twice")
    assert t["subject"].startswith("<script>")  # returned as data; the React UI escapes it


@pytest.mark.parametrize("text", ["🚀🔥💥", "facture payée deux fois", "請求が二重になりました"])
def test_e5_emoji_and_non_english_do_not_crash(client, text):
    assert client.post("/api/similar", json={"subject": text}).status_code == 200


@pytest.mark.parametrize("top_k", [0, 11, "abc", -1])
def test_e7_top_k_out_of_range(client, top_k):
    assert client.post("/api/similar", json={"subject": "charged twice", "top_k": top_k}).status_code == 422


def test_top_k_limits_results(client):
    """Weak, nearly-equal Possible hints are not all shown: the rest is counted instead."""
    res = client.post("/api/similar", json={"subject": "dashboard", "top_k": 1}).json()
    assert len(res["results"]) == 1
    assert res["tie_extended"] is False
    assert res["more_available"] >= 3


def test_e9_unknown_ticket_404(client):
    assert client.get("/api/tickets/T-9999").status_code == 404


def test_r4_case_and_punctuation_do_not_matter(client):
    a = client.post("/api/similar", json={"subject": "Charged TWICE this month!!!"}).json()
    b = client.post("/api/similar", json={"subject": "charged twice, this month"}).json()
    assert a["results"] == b["results"]


# ---- system --------------------------------------------------------------------------
def test_healthz_and_examples(client):
    h = client.get("/healthz").json()
    assert h == {
        "status": "ok",
        "mode": "lexical",
        "requested_mode": "lexical",
        "index_size": 40,
        "open_tickets": 0,
        "created_tickets": 0,
    }
    ex = client.get("/api/examples").json()
    assert [e["ticket_id"] for e in ex] == ["NT-1", "NT-2", "NT-3", "NT-4"]


def test_openapi_docs_available(client):
    assert client.get("/docs").status_code == 200
