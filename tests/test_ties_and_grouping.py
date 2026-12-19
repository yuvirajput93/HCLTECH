"""Ties at the cut-off and grouping by resolution (README checklist T-1 … T-9).

The question these answer: "10 past tickets match with the same score but we show the top 3.
What if the answer is in the other 7?"
"""

from __future__ import annotations

import pytest

from hcltech.core.grouping import cut_with_ties
from tests.conftest import make_client

PROBLEM = {
    "subject": "Charged twice for the same billing cycle",
    "description": "Two identical charges on the card statement for one monthly charge.",
}
QUERY = {
    "subject": "Getting charged twice this month",
    "description": "Customer's card statement shows two charges for a single monthly payment.",
}

FIX_RETRY = (
    "A retry for a previously failed payment double-charged after the original payment succeeded. "
    "Refunded the duplicate charge and added idempotency keys to payment retries."
)
FIX_RETRY_REWORDED = (
    "Refunded the duplicate charge. The double charge came from a payment retry that fired after "
    "the first payment had gone through; engineering added idempotency keys to retries."
)
FIX_HOLD = (
    "The second charge was a pending pre-authorisation hold from the customer's bank, not a real charge. "
    "It dropped off after 3 days; no refund needed."
)

# Twelve fixes that share no vocabulary, so nothing groups.
DISTINCT_FIXES = [
    "Rotated the webhook signing secret.",
    "Cleared the stale browser cache.",
    "Reindexed the analytics warehouse table.",
    "Extended the session timeout setting.",
    "Upgraded the customer's plan tier.",
    "Remapped Okta SAML attributes.",
    "Restarted the stuck nightly scheduler.",
    "Whitelisted our SMTP relay domain.",
    "Corrected timezone offset in exports.",
    "Merged duplicate workspace accounts.",
    "Raised the API quota limit.",
    "Replaced an expired TLS certificate.",
]


def tickets(fixes: list[str], same_text: bool = True) -> list[dict]:
    """One historical ticket per fix. same_text=True → every ticket has an identical score."""
    out = []
    for i, fix in enumerate(fixes):
        out.append(
            {
                "ticket_id": f"T-{100 + i}",
                **PROBLEM,
                "resolution_notes": fix,
                "tags": ["billing"],
                "created_at": f"2025-01-{i + 1:02d}",
                "status": "resolved",
            }
        )
        if not same_text:
            out[-1]["description"] += " extra" * i
    return out


def search(client, top_k: int = 3, **body):
    r = client.post("/api/similar", json={**(body or QUERY), "top_k": top_k})
    assert r.status_code == 200, r.text
    return r.json()


# ---- T-1: ten tied tickets, one fix → one card ----------------------------------------
def test_t1_ten_ties_same_fix_collapse_into_one_card(tmp_path):
    res = search(make_client(tmp_path, tickets([FIX_RETRY] * 10)))
    assert res["banner"] == "strong_match"
    assert len(res["results"]) == 1
    card = res["results"][0]
    assert card["group_size"] == 10
    assert card["ticket_id"] == "T-109"  # newest of the ties represents the fix
    assert [t["ticket_id"] for t in card["same_fix_tickets"]] == [f"T-{100 + i}" for i in range(8, -1, -1)]
    assert res["more_available"] == 0


# ---- T-2: ten tied tickets, two different fixes (7 + 3) → two cards, nothing hidden ----
def test_t2_ten_ties_two_fixes_show_both(tmp_path):
    res = search(make_client(tmp_path, tickets([FIX_RETRY] * 7 + [FIX_HOLD] * 3)))
    sizes = sorted(c["group_size"] for c in res["results"])
    assert sizes == [3, 7]
    notes = {c["resolution_notes"] for c in res["results"]}
    assert notes == {FIX_RETRY, FIX_HOLD}
    assert all(c["band"] == "strong" for c in res["results"])  # UI shows "2 different fixes"


# ---- T-3 / T-4: ten tied tickets, ten different fixes → all ten shown -----------------
def test_t3_ten_distinct_fixes_tied_are_all_shown(tmp_path):
    res = search(make_client(tmp_path, tickets(DISTINCT_FIXES[:10])), top_k=3)
    assert len(res["results"]) == 10
    assert res["tie_extended"] is True
    assert res["more_available"] == 0
    assert len({c["score"] for c in res["results"]}) == 1


def test_t4_tie_extension_is_capped_at_ten(tmp_path):
    res = search(make_client(tmp_path, tickets(DISTINCT_FIXES)), top_k=3)
    assert len(res["results"]) == 10
    assert res["more_available"] == 2  # still counted, never silently dropped


def test_t5_no_ties_means_exactly_top_k(tmp_path):
    """Clearly different scores: the normal cut at top_k applies."""
    records = tickets(DISTINCT_FIXES[:6], same_text=False)
    res = search(make_client(tmp_path, records), top_k=3)
    scores = [c["score"] for c in res["results"]]
    assert scores == sorted(scores, reverse=True)
    assert len(res["results"]) == 3 and res["tie_extended"] is False
    assert res["more_available"] == 3


# ---- T-6: the cut-off rule itself -------------------------------------------------------
@pytest.mark.parametrize(
    ("scores", "top_k", "expected"),
    [
        ([0.60, 0.59, 0.585, 0.50], 2, 3),  # Strong: 0.585 is within 0.02 of 0.59 → shown
        ([0.60, 0.59, 0.56], 2, 2),  # Strong: 0.56 is 0.03 below → cut
        ([0.30, 0.29, 0.29], 1, 1),  # Possible: near-tie is not enough
        ([0.30, 0.30, 0.30, 0.2], 1, 3),  # Possible: exact ties are shown
        ([0.9] * 15, 3, 10),  # never more than the cap
        ([0.5], 3, 1),
        ([], 3, 0),
    ],
)
def test_t6_cut_with_ties(scores, top_k, expected):
    assert cut_with_ties(scores, top_k, margin=0.02, cap=10, strong=0.40) == expected


# ---- T-7: rewording of the same fix groups; a different fix does not ------------------
def three_way(tmp_path, mode, embedder=None):
    records = tickets([FIX_RETRY, FIX_RETRY_REWORDED, FIX_HOLD], same_text=False)
    return search(make_client(tmp_path, records, mode=mode, embedder=embedder))


def test_t7_reworded_fix_groups_lexical(tmp_path):
    res = three_way(tmp_path, "lexical")
    assert sorted(c["group_size"] for c in res["results"]) == [1, 2]


def test_t7_reworded_fix_groups_hybrid(tmp_path, embedder):
    res = three_way(tmp_path, "hybrid", embedder)
    assert res["mode"] == "hybrid"
    assert sorted(c["group_size"] for c in res["results"]) == [1, 2]
    hold = next(c for c in res["results"] if c["group_size"] == 1)
    assert hold["resolution_notes"] == FIX_HOLD


# ---- T-8: real data — 40 different fixes, so nothing is merged ----------------------------
@pytest.mark.parametrize("example", ["NT-1", "NT-2", "NT-3", "NT-4"])
def test_t8_real_tickets_are_never_merged(hybrid_client, client, nt, example):
    for c in (client, hybrid_client):
        res = c.post("/api/similar", json=nt[example]).json()
        assert all(card["group_size"] == 1 for card in res["results"])
        assert res["tie_extended"] is False


# ---- T-9: a newly resolved ticket with the same fix joins the existing card -----------
def test_t9_resolved_ticket_joins_the_existing_fix(client):
    created = client.post("/api/tickets", json=QUERY).json()["ticket"]
    tid = created["ticket_id"]
    assert (
        client.post(f"/api/tickets/{tid}/resolve", json={"resolution_notes": FIX_RETRY_REWORDED}).status_code
        == 200
    )
    res = search(client)
    card = res["results"][0]
    members = {card["ticket_id"], *(t["ticket_id"] for t in card["same_fix_tickets"])}
    assert members == {"T-1303", tid}
    assert card["group_size"] == 2
