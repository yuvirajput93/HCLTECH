# Solution Design: Support Ticket Similarity Assistant (Solari Analytics)

## 1. The problem, restated

Solari's support agents handle about **150 new tickets a day**, and that number will grow. When a ticket
arrives, the agent often doesn't know the problem has been solved before. This costs **time** (they solve
the same problem again) and **consistency** (two customers get two different answers).

**Goal:** when an agent **creates (or receives) a new ticket**, show the past tickets that describe the
**same problem** and **how each was resolved**. If nothing similar exists, say so clearly. Agents can also
**search** the history directly. Once the new ticket is resolved, it becomes searchable too, so the next
agent benefits. The tool **assists** the agent. It never replies to the customer.

## 2. Assumptions

| # | Assumption | Reasoning |
|---|---|---|
| A1 | **"Similar" means the same problem as the customer describes it.** We match the new ticket's `subject + description` against past tickets' `subject + description + tags`. Resolution notes are **shown, not matched on**. | A new ticket has no resolution yet. Resolution text uses engineer vocabulary ("index", "idempotency key") that customers never write, so matching on it adds noise. |
| A2 | Only `status = resolved` tickets are searchable. Newly created tickets stay `open` until an agent resolves them. | An unresolved ticket can't tell the agent how to fix anything. |
| A3 | **Scale:** 150/day ≈ 55k tickets a year. We read "grow a lot" as 3-5× within a year, so we design for **~250k tickets in memory**, with a documented path to 1M+. | This puts a number on "a lot", and that number decides whether we need a vector database (not yet). |
| A4 | **Latency:** under **500 ms p95** for create-and-search or search alone. | The agent is waiting with the ticket open. |
| A5 | History is loaded at startup from a helpdesk **JSON export**. In v1, new tickets are created in **our own UI and API**, which stand in for a helpdesk webhook. | A real helpdesk integration depends on Solari's product (Zendesk, Freshdesk and so on). The API is shaped so that a webhook can call it later. |
| A6 | English only, one tenant (Solari's own support team), internal users. | Matches the data. |
| A7 | New tickets have **no category or tags** at triage time (true of the sample tickets). | So category can't be used as a filter. It is shown as context only. |
| A8 | Show the **top 3** by default (up to 10), each with a **confidence band**. | Agents won't read ten tickets, and a confident wrong suggestion is worse than "no match". |
| A9 | The data is synthetic, so v1 has **no PII handling**. | Called out as a limitation (§7). |
| A10 | "Nothing fancy with AI" means AI must be **optional and justified**. The product must work with AI switched off. | Respects what the customer said. |
| A11 | Created and resolved tickets are kept **in memory**, so they are lost on restart. The demo runs a single instance. | Enough to show the full loop. In production the helpdesk is the system of record (§7). |

## 3. Architecture

```
                 ┌──────────────────── at startup ───────────────────────┐
 tickets.json ─► │ load + Pydantic validation (bad / unresolved rows      │
                 │ skipped and logged)                                    │
                 │ index text = subject ×2 + description + tags           │
                 │   ├─ Lexical:  TF-IDF (uni+bigrams, stop words,        │
                 │   │            sublinear TF) ─► sparse matrix          │
                 │   └─ Semantic: fastembed bge-small-en-v1.5 (optional)  │
                 │                384-d, L2-normalised ─► N × 384 float32 │
                 └────────────────────────────────────────────────────────┘
                                          ▲  add to index on resolve
 Agent UI (React)                         │
  ├─ [New ticket] ──► POST /api/tickets ──┤──► save as OPEN ──┐
  │   (or "Generate sample")              │                   │
  ├─ [Search]     ──► POST /api/similar ──┼───────────────────┤
  └─ [Resolve]    ──► POST /api/tickets/{id}/resolve ─────────┘ (status = resolved)
                                                              ▼
              Similarity engine: lexical cosine + semantic cosine
              fused = w·semantic + (1−w)·lexical      (w = 0 in lexical mode)
              Bands: Strong ≥ 0.40 · Possible ≥ 0.15 · below: hidden (lexical: 0.35 / 0.15)
              Group by resolution: one card per distinct fix ("used in N tickets")
              Tie-aware cut: top_k, extended while the next fix is tied (max 10)
              Banner: "Strong match found" / "No confident match"
                                                              ▼
              Result cards: ID · subject · band · score · matched terms · ×N same fix ·
                            RESOLUTION (prominent) · tags · category · date
```

**Deployment:** one container on **AWS App Runner**. The embedding model is baked into the image at build
time, so there is no model download on cold start. The history index is built in memory at startup (instant
for 40 tickets, minutes for 250k). Tickets created in the demo live in memory, so the demo must run with a
single instance. In production the container becomes stateless again, because tickets live in the helpdesk
(§7).

**API**

| Method / path | Purpose |
|---|---|
| `GET /` | Agent UI with three tabs: **New ticket**, **Search history** and **Tickets** (created this session) |
| `POST /api/tickets` | **Create:** `{subject, description}` → saved as `open` with a new ID (`N-0001`…). Returns `{ticket, similar}`, where `similar` has the same shape as `/api/similar`. One call does create, search and result. |
| `GET /api/tickets?status=open` | List the tickets created in this session |
| `GET /api/tickets/{id}` | One full ticket, historical or created (404 if unknown) |
| `POST /api/tickets/{id}/resolve` | `{resolution_notes, tags?}` → status `resolved`, **added to the index right away** |
| `POST /api/similar` | **Search only:** `{subject?, description?, top_k=3}` → `{banner, mode, results[...], tie_extended, more_available}`. Each result is one distinct fix and carries `group_size` and `same_fix_tickets`. Nothing is saved. |
| `GET /api/examples` | The four sample new tickets, used by the **Generate sample** button |
| `GET /healthz` | Liveness, index size, active mode (`hybrid` / `lexical`) |

### 3.1 Implementation details

- **Query text:** `subject + " " + description`, each cut to 5,000 characters. The subject is doubled only
  on the index side. This is the setup measured in §6.2.
- **Semantic score rescaling:** raw embedding cosine scores are compressed. Measured with
  bge-small on this data: unrelated tickets score 0.5–0.6, true matches 0.80–0.92, and the Snowflake ticket
  0.72. So before fusion we rescale: `sem = clip((cos − floor) / (1 − floor), 0, 1)` with **`floor = 0.6`**.
  Without this, Snowflake's fused score would be ≈ 0.49 and it would show as a Strong match.
- **Fusion defaults:** `w = 0.5`, hybrid **Strong ≥ 0.40, Possible ≥ 0.15**. `eval/run_eval.py --sweep`
  grid-searches floor, weight and thresholds. The best setting found was within noise of these defaults (§6.2).
  All of them are environment variables, so they can be retuned without code changes.
- **Bands:** each result gets its own band (Strong / Possible / hidden). The **banner** follows the top
  result: "Strong match found" if it is Strong, otherwise "No confident match".
- **Matched terms:** the query's terms that also appear in the matched ticket, ordered by their TF-IDF
  weight in that ticket. At most 5 are shown.
- **Created tickets:** ID `N-0001`, `N-0002` … from a counter under a lock. `created_at` = today,
  `category = null`, `tags = []` until resolved.
- **Concurrency on resolve:** the index is an immutable snapshot. Resolve builds a new snapshot (re-fits
  TF-IDF and appends one embedding) and swaps the reference in one step, under a write lock. Searches never
  see a half-built index.
- **How many cards are shown, and what happens on ties:** see §3.2.
- **Generate sample:** cycles through NT-1 … NT-4 from `/api/examples` and fills the form. The agent can
  edit the text before clicking **Create**.
- **Code layout:** `routes/` (HTTP paths) → `controllers/` (map errors to 404/409) → `services/`
  (business rules) → `core/` engine + `repositories/` store. The React build is served by the same
  FastAPI app, so UI and API share one origin and one container.

### 3.2 How many results the agent sees: not tied vs tied

The question this answers: *"10 past tickets have the same score, but we only show the top 3. What if the
answer is in the other 7?"* After scoring, every search runs two more steps.

**Step 1: group by fix.** Matched tickets whose resolution notes say the same thing become **one card**,
shown through its best-scoring ticket and marked *"Fix used in N tickets"*. So a card is a distinct answer,
not a ticket. *How:* resolution notes get their own vectors (embeddings in hybrid mode, TF-IDF in lexical mode).
Candidates are walked in score order, and each joins the first card whose best ticket's resolution is at least
**0.85** similar (lexical **0.25**); otherwise it starts a new card. Calibrated on the 40 real resolutions:
different fixes reach at most 0.80 / 0.15, and rewordings of one fix score 0.90+ / 0.29+. The thresholds lean
toward *not* merging, because a wrong merge hides an answer while a missed merge only adds one extra card. Only
the top 200 candidates are grouped, so the cost stays flat as history grows (~2 ms).

**Step 2: cut at `top_k` (default 3), but never inside a tie.** The next card is compared with the last card
that would be shown:

| Last card that would be shown is… | The next card counts as **tied** if its score is… | Why |
|---|---|---|
| **Strong** | within **0.02** | A hidden Strong answer is the costly mistake, and 0.02 is below what these scores can meaningfully separate |
| **Possible** | **exactly equal** (to 4 decimals) | These are weak hints; adding near-equal ones would only clutter the screen, so they're counted instead |

- **Not tied (the normal case):** exactly `top_k` cards. Other cards above the Possible line are *counted*
  (`more_available`) and offered behind **Show N more**, which asks again with `top_k = 10`. If fewer cards pass
  the Possible line, fewer are shown: NT-3 shows 2 cards, not 3, because only 2 pass it.
- **Tied:** the list keeps growing past `top_k` until the tie ends, **up to 10 cards**. The response says
  `tie_extended: true` and the UI notes *"Nothing tied was hidden"*. Anything beyond 10 is counted in
  `more_available`, never dropped silently. Cards still tied are ordered newest first, then by ID, so the
  order is stable.
- **Different fixes:** if two or more cards are Strong, the UI warns *"N different fixes have been used for this
  problem"*. That's Jamie's consistency problem made visible, so the agent picks one deliberately.
- The **banner** is unaffected: it always follows the top card.

**Worked example: 10 past tickets with the same score, `top_k = 3`**

| The 10 tied tickets were fixed… | The agent sees |
|---|---|
| all the same way | **1 card ×10**; the other 9 tickets one click away |
| two ways (7 + 3) | **2 cards (×7, ×3)** and the "2 different fixes" warning |
| 10 different ways | **all 10 cards**, with "Nothing tied was hidden" |
| 12 different ways | **10 cards** (the cap), with "2 more not shown" |

On the real data none of this triggers: the 40 historical tickets have 40 different fixes and no ties, so
NT-1 … NT-4 behave exactly as in §6.2. The tie demo (§6.1, part 2) uses tickets created for the purpose.

## 4. Key design choices and trade-offs

| Decision | Alternatives considered | Why this choice |
|---|---|---|
| **Hybrid: TF-IDF plus embeddings** | Keywords only; embeddings only; an LLM that judges every pair | Keywords catch exact technical words (`SAML`, `429`, `Okta`) and show *why* a ticket matched. Embeddings catch the same problem in different words ("shows nothing" ≈ "blank"). An LLM per query is slow and costly, and adds nothing to ranking at this scale. |
| **Replace the starter scorer, don't extend it** | Patch `ticket_utils.py` | Its score divides by the new ticket's word count only. It has no stop words or term weighting, ignores tags, never returns resolutions, has no "no match" path, and reprocesses the whole history on every query. Its Snowflake score (0.20) is too close to real matches (0.31) to tell them apart (§6). |
| **Weighted score fusion, not rank fusion (RRF)** | Reciprocal Rank Fusion | RRF uses only ranks. That throws away the absolute score we need to decide "no confident match". |
| **Confidence threshold, not always top-k** | Always show the 3 best | The brief's Snowflake case: showing three unrelated tickets as "similar" erodes agent trust. |
| **One card per distinct fix, not per ticket** (§3.2) | Plain top-k tickets; MMR diversity re-ranking | The agent needs *which answer we gave*, not which ticket. If 10 tickets tie and 7 share a fix, a per-ticket top 3 could show the same fix three times and hide the other one. Grouping shows both ("used in 7" / "used in 3"), and warns when different fixes were used for the same problem. MMR only diversifies; grouping also counts how often each fix was used. |
| **Never hide a tied answer** (tie-aware cut, §3.2) | Fixed top 3 with a tie-break; always show 10 | A fixed cut between equal scores is arbitrary: it hides answers the score can't rank lower. Always showing 10 buries the agent in weak hints. So the list grows only when the cut would split a tie, generously in the Strong band (within 0.02) and only for exact ties among Possible hints. Everything else is counted and offered behind **Show more**. |
| **Create → search in one call** | Separate create and search calls from the UI | The agent's real moment is "a ticket just arrived". One call keeps the UI simple and matches the future helpdesk webhook (ticket created → suggestions posted). |
| **Resolve → indexed immediately** | Nightly re-index only | This closes the loop: a brand-new problem (Snowflake) is matched the next time it appears. TF-IDF is re-fitted on resolve, so new words like "snowflake" join the vocabulary. That takes milliseconds at 40 tickets but seconds at 50k (measured), so at scale the embedding is appended right away and TF-IDF is rebuilt in the background. |
| **In-memory store for created tickets** | SQLite / Postgres / Firestore | No extra infrastructure for a demo. The cost is that tickets are lost on restart and there is one instance. A database or helpdesk-as-source is the first production step (§7). |
| **Self-hosted small embedding model (fastembed / ONNX)** | OpenAI / Vertex / Azure embedding APIs; sentence-transformers + PyTorch | No per-call cost, no network hop, and ticket text never leaves our container. The ONNX runtime keeps the whole image (UI + API + model) at 1.5 GB; a PyTorch stack would add several GB more. |
| **In-memory brute-force search** | FAISS, pgvector, a managed vector DB | 250k × 384 floats ≈ 380 MB and a few ms per query. A vector DB is infrastructure we don't need yet; it is the documented next step (§7). |
| **Lexical-only kill switch** (`SIMILARITY_MODE=lexical`) | AI always on | Honours "nothing fancy" (A10), and is the fallback if the model fails to load. |
| **LLM one-line fix summary: optional, precomputed offline** | Generate at request time | Historical resolutions don't change, so each is summarised once: no added latency, near-zero cost, and the output can be reviewed before agents see it. Each summary uses only that ticket's own resolution. |

## 5. Tech stack: what each piece solves

| Tool | Problem it solves | How |
|---|---|---|
| **Python 3.12 + uv** | Fast development and reproducible builds | The best text/ML ecosystem; `uv.lock` pins the same dependencies locally and in Docker. |
| **FastAPI + Uvicorn** | A typed HTTP API, quick to build and demo | Request and response models with validation, plus an automatic `/docs` page for the panel. |
| **Pydantic v2** | Bad data failing silently | Validates `tickets.json` and every API body; bad records are skipped and logged at load time. |
| **scikit-learn `TfidfVectorizer`** | Keyword matching that weighs rare words | Stop words, IDF weighting, bigrams and sublinear TF; cosine scores in [0, 1] suit thresholds. |
| **NumPy** | Fast similarity without a database | One matrix-vector product scores every ticket (milliseconds at 250k). |
| **fastembed (`BAAI/bge-small-en-v1.5`)** | Paraphrases that keywords miss | A small English model on ONNX Runtime: CPU-only, no API key, data stays local. |
| **React + Vite + TypeScript** | An agent-facing screen that's easy to extend | Three tabs (**New ticket / Search history / Tickets**) with typed API calls. Built to static files that FastAPI serves, so it's one origin and one deploy. React escapes all ticket text by default (test E-4). |
| **pytest + ruff** | Correctness and readable code | Tests for ranking, thresholds, edge cases and the API (§6). Lint and format in one tool. |
| **Docker + AWS App Runner** | Hosting on a hyperscaler | One ECR image provides the UI and API over HTTPS. This demo needs a single instance because its writable ticket state is in memory; durable shared storage is required before scaling out. |

## 6. Demo flow, test plan and expected outcomes

### 6.1 Demo script (what the panel will see)

**Part 1: the core flow** (a clean server with the 40 real tickets)

| Step | Action in the UI | Expected result |
|---|---|---|
| 1 | **New ticket → Generate sample** (NT-3 "charged twice") → **Create** | Saved as `N-0001` (open). Banner **Strong match**: T-1303 (0.64), with its resolution at the top |
| 2 | **New ticket**: NT-2 "revenue chart shows nothing" | T-1201 ranked 1 even though it says "blank", not "nothing". Hybrid lifts it from 0.42 to 0.59 |
| 3 | **Search history**: type `SAML login blank` | T-1002 ranked 1 (*Possible*, 0.34): short queries match less text. Matched terms `saml`, `login` highlighted |
| 4 | **New ticket**: NT-4 Snowflake integration failing | Banner **No confident match**. T-1105 / T-1102 / T-1101 shown greyed as *Possible (loosely related)* |
| 5 | **Resolve** the Snowflake ticket (`N-0003` if steps 1, 2 and 4 ran in order) with notes ("Snowflake network policy blocked our egress IPs; customer allow-listed them") | Status → resolved, index size +1 (visible in `/healthz`) |
| 6 | **New ticket**: "Snowflake sync keeps failing with a connection error" | **Strong match** (0.48): the ticket from step 5, with its fix. The system learns as volume grows |
| 7 | **New ticket** "charged twice", then resolve it with a reworded version of T-1303's fix ("refunded the duplicate charge… idempotency keys"). Then **search** "Charged twice on my card this month" | **One card ×2**: the new ticket and T-1303 are grouped as one fix, not shown twice (§3.2) |
| 8 | **Search history**: `dashboard` | **Not tied:** 3 cards and **Show 3 more**; clicking it shows 6 (all that pass the Possible line) |
| 9 | *(Optional)* restart with `SIMILARITY_MODE=lexical` | Steps 1, 3 and 4 still work with no AI at all |

**Part 2: ties** (a second server, preloaded by `scripts/demo_cases.py` with identical tickets; see README).
In **Search history**:

| Step | Search | Expected result (measured) |
|---|---|---|
| 10 | `Weekly KPI digest email arrives twice every Monday` (5 tied, same fix) | **One card ×5** (0.98) |
| 11 | `Heatmap widget colours are inverted after switching theme` (6 tied, 4 + 2 fixes) | **Two cards ×4 and ×2**, both Strong, plus the "2 different fixes" warning |
| 12 | `Workspace logo upload fails saying file is too large` (10 tied, 10 fixes) | **All 10 cards** although top 3 was asked, plus "Nothing tied was hidden" |
| 13 | `Custom domain certificate stuck in pending state` (12 tied, 12 fixes) | **10 cards** (the cap), plus "2 more weaker matches not shown" |

### 6.2 Measured results

Measured on the four sample tickets (TF-IDF: subject ×2 + description + tags, uni+bigrams, English stop
words, sublinear TF; lexical only):

| New ticket | Expected best match | Starter scorer top-3 (score) | TF-IDF top-3 (score) |
|---|---|---|---|
| NT-1 password reset email never arrives | T-1001 (related), T-1403 (email delivery) | 1001 (.31), 1004 (.23), 1403 (.23) | **1001 (.58)**, 1403 (.12), 1304 (.07) |
| NT-2 revenue chart shows nothing | T-1201 | 1201 (.50), 1002 (.27), 1404 (.27) | **1201 (.42)**, 1501 (.12), 1205 (.11) |
| NT-3 charged twice | T-1303 | 1303 (.67), 1102 (.19), 1301 (.19) | **1303 (.49)**, 1302 (.12), 1304 (.09) |
| NT-4 Snowflake integration failing | *No confident match* | 1102 (.20), 1105 (.20), 1004 (.17) | 1105 (.26), 1102 (.20), 1101 (.18) |

TF-IDF puts the right ticket first for NT-1 to NT-3. It also separates them from the Snowflake case: true
matches score **≥ 0.42**, while Snowflake's best is **0.26**. The starter scorer has no such margin (0.20 vs 0.31).

**Lexical thresholds: Strong ≥ 0.35, Possible ≥ 0.15.** Strong sits between 0.26 and 0.42, so it isn't on
top of NT-2's 0.42.

**Hybrid vs the alternatives** (`eval/run_eval.py`): 23 labelled queries. These are NT-1…NT-4, 15
paraphrases of past tickets in different words, and 4 off-topic queries.

| Scorer | Recall@3 | No-match correct | Margin* |
|---|---|---|---|
| Starter keyword overlap | 1.00 | n/a (always shows 3) | −0.44 |
| TF-IDF only | 0.94 (misses "app keeps logging me out" → T-1005) | 5/5 | 0.16 |
| Embeddings only | 1.00 | n/a | 0.08 |
| **Hybrid** | **1.00** | **5/5** | **0.27** |

\*Margin = the weakest true Strong match's score minus the best-scoring "no match" query. Every scorer *ranks*
well on 40 tickets. The real difference is telling "we solved this" from "this is new". The starter scorer
can't do that with any threshold, and hybrid has the widest gap. Hybrid fused scores: NT-1 0.54, NT-2 0.59,
NT-3 0.64, Snowflake 0.27. T-1403 stays at ≈ 0.13 for NT-1 in both modes, below Possible, so the agent sees only
T-1001 and must read its resolution (a different root cause). With 23 queries this is a sanity check, not a
production calibration.

**Speed** (`eval/bench.py`, laptop CPU): 9 ms p50 / 11 ms p95 on the live server. With 50,000 tickets,
including grouping, 14 ms p50 / ~50 ms p95 (7 s index build, ~430 MB). The p95 tail was the same with grouping
switched off, so it is machine noise, not grouping. Far inside the 500 ms target (A4).

### 6.3 Test plan

The full test plan is in [README.md → Testing](README.md#testing-the-three-demo-scenarios). It is built around three
scenarios: **(A)** a similar ticket already exists, so we show it and its fix; **(B)** a new kind of ticket
has no good match, so we say "No confident match"; **(C)** that new ticket is resolved, and the next
similar one finds it. A fourth group covers **ties and grouping**: 10 tickets with the same score and one
fix, two fixes, or ten fixes; the 10-card cap; and a reworded fix joining its group. It also covers the API,
input validation, data loading and scale (78 automated tests). `scripts/demo_cases.py` runs the same tie cases
against a live server (8/8 pass), so they can be checked by hand in the UI.

## 7. What I'd do with more time, data or budget

- **Helpdesk integration instead of our own create form:** a Zendesk/Freshdesk webhook on "ticket created"
  calls `/api/tickets`, and the results are posted as an internal note or sidebar app. A webhook on "ticket
  solved" calls `/resolve`. The helpdesk is the system of record, so our container becomes stateless and can
  scale out freely.
- **Persistence:** store created tickets and the index in Postgres + pgvector (Cloud SQL), or rebuild the
  index from the helpdesk on startup. This removes the restart and single-instance limits (A11).
- **Scale past ~1M tickets:** move to an ANN index (FAISS / pgvector HNSW / Vertex AI Vector Search). Add
  tickets incrementally and rebuild TF-IDF in the background.
- **Agent feedback:** 👍/👎 per result, logged and used to re-tune weights and thresholds, and later to train a
  re-ranker. Feedback is also the better tie-breaker: rank tied fixes by "worked before", then how often they
  were used, then newest, and push down fixes on tickets that were reopened.
- **Freshness and consistency:** a recency boost; leads can mark old resolutions "superseded"; the "different
  fixes" warning (§4) becomes a queue for a lead to pick the canonical fix and write a KB article.
- **PII redaction** (emails, phones, names) before indexing; auth/SSO for agents; per-customer data isolation.
- **Multilingual:** swap in a multilingual embedding model (e.g. multilingual-e5-small).
- **Incident spikes:** cluster today's new tickets and alert when several similar ones arrive within an hour.
- **LLM bonus:** offline one-line fix summaries for each resolved ticket, reviewed before agents see them.
