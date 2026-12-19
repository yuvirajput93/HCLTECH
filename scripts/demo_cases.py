"""Manual demo cases against a running server: top 3 vs top 10, ties, grouping, no-match.

Usage (server must be running):
    uv run python scripts/demo_cases.py                      # http://127.0.0.1:8000
    uv run python scripts/demo_cases.py http://127.0.0.1:8001

Cases 3-6 create and resolve tickets through the API to build tied data (the 40 real
tickets never tie). That changes the server's in-memory state: restart the server to reset.
After the script runs, paste each case's subject into the UI's "Search history" tab to see
the same result on screen.
"""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000").rstrip("/")
results: list[tuple[str, bool]] = []


def call(method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        BASE + path, data=data, method=method, headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(req) as resp:
            return resp.status, json.load(resp)
    except urllib.error.HTTPError as err:
        return err.code, json.load(err)


def search(subject: str, top_k: int = 3, description: str = "") -> dict:
    status, body = call(
        "POST", "/api/similar", {"subject": subject, "description": description, "top_k": top_k}
    )
    assert status == 200, body
    return body


def seed(subject: str, description: str, fixes: list[str]) -> list[str]:
    """Create one identical ticket per fix and resolve it with that fix → identical scores."""
    ids = []
    for fix in fixes:
        _, created = call("POST", "/api/tickets", {"subject": subject, "description": description})
        tid = created["ticket"]["ticket_id"]
        status, _ = call("POST", f"/api/tickets/{tid}/resolve", {"resolution_notes": fix})
        assert status == 200
        ids.append(tid)
    return ids


def show(res: dict) -> None:
    banner = "STRONG MATCH" if res["banner"] == "strong_match" else "NO CONFIDENT MATCH"
    print(
        f"   banner: {banner} | cards: {len(res['results'])} | tie_extended: {res['tie_extended']}"
        f" | more_available: {res['more_available']}"
    )
    for i, r in enumerate(res["results"], 1):
        group = f" x{r['group_size']}" if r["group_size"] > 1 else ""
        fix = (r["resolution_notes"] or "")[:60]
        print(f"   #{i:<2} {r['ticket_id']:<7}{group:<5} {r['band']:<8} {r['score']:.3f}  fix: {fix}")


def case(title: str, what: str, ui_hint: str, check: bool) -> None:
    results.append((title, check))
    print(f"   -> {'PASS' if check else 'FAIL'}: {what}")
    print(f"   UI: {ui_hint}\n")


def heading(title: str) -> None:
    print("=" * 96 + f"\n{title}\n" + "-" * 96)


# ---- setup ---------------------------------------------------------------------------
try:
    _, health = call("GET", "/healthz")
except urllib.error.URLError:
    sys.exit(f"Server not reachable at {BASE}. Start it first (see README 'How to run').")
print(f"Server {BASE}: mode={health['mode']}, {health['index_size']} resolved tickets indexed\n")
if health["created_tickets"]:
    sys.exit(
        f"This server already has {health['created_tickets']} tickets created since it started (e.g. by an "
        "earlier run of this script), so the tie counts would be wrong. Restart the server, then run this again."
    )
_, examples = call("GET", "/api/examples")
NT = {e["ticket_id"]: e for e in examples}  # the same samples as the UI's Generate sample button

# ---- 1. normal case: top 3 ---------------------------------------------------------------
heading("CASE 1 - Existing ticket, normal top 3 (NT-3 'charged twice')")
r = search(NT["NT-3"]["subject"], description=NT["NT-3"]["description"])
show(r)
case(
    "1",
    "T-1303 is #1 and Strong; at most 3 cards (only those above the Possible line)",
    "New ticket tab -> Generate sample until NT-3 -> Create",
    r["banner"] == "strong_match" and r["results"][0]["ticket_id"] == "T-1303" and len(r["results"]) <= 3,
)

# ---- 2. top 3 vs top 10 --------------------------------------------------------------------
heading("CASE 2 - Top 3 vs top 10 (vague query 'dashboard')")
r3, r10 = search("dashboard", 3), search("dashboard", 10)
print(" top_k=3:")
show(r3)
print(" top_k=10 (what 'Show more' asks for):")
show(r10)
case(
    "2",
    "top_k=3 shows 3 cards and counts the rest; top_k=10 shows more cards",
    "Search history -> 'dashboard' -> 3 cards + 'Show N more' button -> click it",
    len(r3["results"]) == 3 and r3["more_available"] > 0 and len(r10["results"]) > len(r3["results"]),
)

# ---- 3. ties, one fix ------------------------------------------------------------------------
S3 = "Weekly KPI digest email arrives twice every Monday"
D3 = "Every Monday the weekly KPI digest is delivered two times to the whole team."
FIX_A = "The digest scheduler ran on two app servers after a failover. Disabled the duplicate cron on the standby node."
heading(f"CASE 3 - 5 tickets with the SAME score and the SAME fix  ('{S3}')")
seed(S3, D3, [FIX_A] * 5)
r = search(S3, description=D3)
show(r)
strong = [c for c in r["results"] if c["band"] == "strong"]
case(
    "3",
    "ONE Strong card x5: repeats of one fix collapse into one card (weak 'Possible' hints may follow)",
    f"Search history -> '{S3}' -> one card with 'x5', click 'Fix used in 5 tickets'",
    len(strong) == 1 and strong[0]["group_size"] == 5,
)

# ---- 4. ties, two fixes ----------------------------------------------------------------------
S4 = "Heatmap widget colours are inverted after switching theme"
D4 = "After changing to dark theme, the heatmap shows high values in light colours and low values dark."
FIX_B = (
    "Theme palette was applied in reverse for diverging scales. Patched the palette order in widget settings."
)
FIX_C = "Customer had 'invert scale' ticked in the widget's advanced options. Unticked it with them."
heading(f"CASE 4 - 6 tickets with the SAME score, TWO different fixes (4 + 2)  ('{S4}')")
seed(S4, D4, [FIX_B] * 4 + [FIX_C] * 2)
r = search(S4, description=D4)
show(r)
case(
    "4",
    "TWO cards (x4 and x2), both Strong -> UI warns '2 different fixes'",
    f"Search history -> '{S4}' -> two cards + orange '2 different fixes' note",
    sorted(c["group_size"] for c in r["results"]) == [2, 4]
    and all(c["band"] == "strong" for c in r["results"]),
)

# ---- 5. ten ties, ten fixes ------------------------------------------------------------------
S5 = "Workspace logo upload fails saying file is too large"
D5 = "Uploading a 300 KB PNG as the workspace logo fails with 'file too large'."
TEN_FIXES = [
    "Image proxy limit was 256 KB; raised it to 2 MB.",
    "Customer's browser extension stripped the upload; asked them to disable it.",
    "Corporate firewall blocked multipart uploads; whitelisted our domain.",
    "File was actually a 12 MB TIFF renamed to .png; converted it for them.",
    "CDN cache served an old error page; purged the CDN.",
    "Storage bucket quota for the tenant was full; archived old exports.",
    "Logo endpoint rejected transparent PNGs; deployed a patch.",
    "Session expired mid-upload; re-logged in and it worked.",
    "Workspace was on the free plan, which disables custom logos; upgraded plan.",
    "Mobile app version 3.1 had an upload bug; told customer to update the app.",
]
heading(f"CASE 5 - 10 tickets with the SAME score, 10 DIFFERENT fixes, asking top 3  ('{S5}')")
seed(S5, D5, TEN_FIXES)
r = search(S5, top_k=3, description=D5)
show(r)
case(
    "5",
    "ALL 10 cards shown although top 3 was asked (tie_extended) - no tied answer hidden",
    f"Search history -> '{S5}' -> 10 cards + blue 'Nothing tied was hidden' note",
    len(r["results"]) == 10 and r["tie_extended"] and r["more_available"] == 0,
)

# ---- 6. twelve ties: the cap ------------------------------------------------------------------
S6 = "Custom domain certificate stuck in pending state"
D6 = "The customer's custom domain has shown certificate status 'pending' for two days."
TWELVE_FIXES = [
    "DNS CNAME pointed to the old load balancer; updated the record.",
    "CAA record only allowed another authority; added ours.",
    "Domain had a typo in the dashboard settings; corrected it.",
    "Certificate job queue was paused during maintenance; resumed it.",
    "Customer's registrar had DNSSEC misconfigured; they fixed the DS record.",
    "Rate limit at the certificate authority; retried after an hour.",
    "Apex domain used instead of subdomain; switched to www.",
    "Proxy service in front of the domain intercepted validation; paused the proxy.",
    "Old TXT validation token left over; removed it and re-issued.",
    "IPv6 AAAA record pointed elsewhere; deleted the stale record.",
    "Domain had expired at the registrar; customer renewed it.",
    "Wildcard requested on the starter plan; issued a single-host certificate instead.",
]
heading(f"CASE 6 - 12 tickets with the SAME score, 12 DIFFERENT fixes: the 10-card cap  ('{S6}')")
seed(S6, D6, TWELVE_FIXES)
r = search(S6, top_k=3, description=D6)
show(r)
case(
    "6",
    "10 cards (the cap) and more_available = 2 - the extra 2 are counted, not silently dropped",
    f"Search history -> '{S6}' -> 10 cards; '2 more weaker matches not shown' note",
    len(r["results"]) == 10 and r["more_available"] == 2,
)

# ---- 7. no match ---------------------------------------------------------------------------
heading("CASE 7 - Nothing similar (NT-4 Snowflake, and an off-topic question)")
r = search(NT["NT-4"]["subject"], description=NT["NT-4"]["description"])
show(r)
off = search("what's the weather in Delhi")
show(off)
case(
    "7",
    "Snowflake: NO CONFIDENT MATCH with only greyed 'Possible' hints; weather: zero cards",
    "New ticket -> Generate sample until NT-4 -> Create",
    r["banner"] == "no_confident_match"
    and all(c["band"] == "possible" for c in r["results"])
    and off["results"] == [],
)

# ---- 8. validation ----------------------------------------------------------------------------
heading("CASE 8 - Bad input is rejected with a clear message")
codes = {
    "empty subject and description": call("POST", "/api/similar", {"subject": "", "description": ""})[0],
    "top_k = 11": call("POST", "/api/similar", {"subject": "x", "top_k": 11})[0],
    "resolve a historical ticket": call("POST", "/api/tickets/T-1001/resolve", {"resolution_notes": "x"})[0],
    "unknown ticket": call("GET", "/api/tickets/T-9999")[0],
}
for name, code in codes.items():
    print(f"   {name:<32} -> HTTP {code}")
case(
    "8",
    "422 / 422 / 409 / 404",
    "New ticket -> click Create with both fields empty -> red message",
    list(codes.values()) == [422, 422, 409, 404],
)

# ---- summary --------------------------------------------------------------------------------
print("=" * 96)
passed = sum(ok for _, ok in results)
print(f"{passed}/{len(results)} cases passed. Restart the server to clear the tickets these cases created.")
sys.exit(0 if passed == len(results) else 1)
