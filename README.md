# Support Ticket Similarity Assistant (Solari Analytics)

When an agent creates a new support ticket, this app shows the most similar **past resolved tickets** and
**how each was fixed**. If nothing similar exists, it says **"No confident match"** instead of guessing.
Agents can also search the history directly. When a ticket is resolved, it becomes searchable straight away.

## What's in this submission

| Path | What it is |
|---|---|
| [SOLUTION_DESIGN.md](SOLUTION_DESIGN.md) | The problem restated, assumptions, architecture, trade-offs, demo script, future work |
| `README.md` (this file) | How to run it, the test plan and demo scenarios, results, known limitations |
| `src/hcltech/` | FastAPI backend (layout below) |
| `frontend/` | React + Vite + TypeScript agent UI, built into `frontend/dist` and served by FastAPI |
| `data/` | The provided `tickets.json` (40 historical tickets) and `new_tickets_example.json` (NT-1 … NT-4) |
| `tests/` | pytest suite: 78 tests covering the demo scenarios and the checklist below |
| `eval/` | `run_eval.py` (Recall@3, MRR, no-match accuracy, parameter sweep), `labels.json`, `bench.py` (scale), `starter_scorer.py` (the starter kit's scorer, kept as the baseline) |
| `scripts/demo_cases.py` | 8 manual demo cases against a running server, including ties (prints PASS/FAIL and what to search in the UI) |
| `Dockerfile` | One image with the UI, the API and the embedding model, for AWS App Runner or another container host |
| `.github/workflows/ci.yml` | GitHub Actions checks for backend tests/lint and frontend lint/build |

### Backend layout

```
src/hcltech/
├── app.py                  # application factory: wires everything, serves the React build
├── config.py               # all tunables, read from environment variables
├── schemas.py              # Pydantic models: Ticket + every request/response body
├── routes/                 # HTTP layer: paths, status codes, OpenAPI docs
│   ├── tickets.py          #   POST/GET /api/tickets, GET /api/tickets/{id}, POST /api/tickets/{id}/resolve
│   ├── search.py           #   POST /api/similar
│   └── system.py           #   GET /healthz, GET /api/examples
├── controllers/            # call the service, map domain errors → 404 / 409
├── services/               # business rules: create, search, resolve (no HTTP code)
├── repositories/           # in-memory ticket store + N-0001 ID generator
└── core/                   # the similarity engine
    ├── loader.py           #   validate the JSON export, skip bad records
    ├── text.py             #   what text is indexed / queried
    ├── lexical.py          #   TF-IDF index + "matched terms"
    ├── semantic.py         #   fastembed model, score rescaling, fallback
    ├── grouping.py         #   one card per distinct fix + tie-aware cut-off
    └── engine.py           #   fusion, bands, ranking, snapshot swap on resolve
```

## How to run

Requires [uv](https://docs.astral.sh/uv/) (it installs Python 3.12 itself) and Node 20+, or just Docker.

```bash
# backend + built UI on one origin: http://127.0.0.1:8000
uv sync
cd frontend && npm ci && npm run build && cd ..
uv run uvicorn hcltech.app:create_app --factory --port 8000

# keyword-only mode (no AI model loaded)
SIMILARITY_MODE=lexical uv run uvicorn hcltech.app:create_app --factory

# UI development with hot reload (Vite on :5173 proxies /api to :8000)
cd frontend && npm run dev

# tests, lint, evaluation, scale check
uv run pytest
uv run ruff check .
uv run python eval/run_eval.py --sweep
uv run python eval/bench.py 50000

# container (UI + API + model in one image)
docker build -t ticket-similarity .
docker run -p 8080:8080 ticket-similarity          # http://127.0.0.1:8080
```

The first hybrid start downloads the embedding model (~130 MB) into `.cache/fastembed/`. The Docker image
already contains it. Interactive API docs are at `/docs`.

**On Windows (PowerShell)** the commands are the same, except environment variables:

```powershell
uv run uvicorn hcltech.app:create_app --factory --port 8000           # http://127.0.0.1:8000
$env:SIMILARITY_MODE="lexical"; uv run uvicorn hcltech.app:create_app --factory --port 8000
Remove-Item Env:SIMILARITY_MODE                                        # back to hybrid
```

Open `http://127.0.0.1:<port>` rather than `localhost`: on Windows `localhost` tries IPv6 first and adds
~200 ms to every request. To run on **another port**, change `--port`, e.g. `--port 8080`. Stop a server with
`Ctrl+C`.

### Demo setup: two servers

Created tickets live in memory, and the tie cases need tickets created for the purpose. So the demo uses two
servers side by side:

| Port | Contents | Start it with | Use it for |
|---|---|---|---|
| **8000** | The 40 real tickets only | `uv run uvicorn hcltech.app:create_app --factory --port 8000` | Demo part 1: NT-1 … NT-4, resolve Snowflake (SOLUTION_DESIGN §6.1) |
| **8080** | The 40 real tickets plus 33 tie examples | the same command with `--port 8080`, then `uv run python scripts/demo_cases.py http://127.0.0.1:8080` | Demo part 2: ties (below) |

Restarting a server resets it to the 40 real tickets.

### Optional alternative: Deploy to AWS App Runner

The Docker image is built for port `8080`. Push it to Amazon ECR, then create an App Runner service
from that ECR image. Replace the account ID and region below with your AWS values; use a unique image
tag for each release.

```bash
AWS_REGION=ap-south-1
AWS_ACCOUNT_ID=123456789012
ECR_REPOSITORY=ticket-similarity
IMAGE_TAG=release-1
ECR_URI="${AWS_ACCOUNT_ID}.dkr.ecr.${AWS_REGION}.amazonaws.com/${ECR_REPOSITORY}"

aws ecr create-repository --repository-name "$ECR_REPOSITORY" --region "$AWS_REGION"
aws ecr get-login-password --region "$AWS_REGION" \
  | docker login --username AWS --password-stdin "${AWS_ACCOUNT_ID}.dkr.ecr.${AWS_REGION}.amazonaws.com"
docker build -t "${ECR_REPOSITORY}:${IMAGE_TAG}" .
docker tag "${ECR_REPOSITORY}:${IMAGE_TAG}" "${ECR_URI}:${IMAGE_TAG}"
docker push "${ECR_URI}:${IMAGE_TAG}"
```

In the AWS console, create an **App Runner** service using the ECR image and an ECR access role.
Configure the container port as `8080`, the HTTP health check path as `/healthz`, and set the service
to one instance while using this in-memory demo. The app uses `hybrid` mode by default and has no
required secrets. Set `SIMILARITY_MODE=lexical` only if you specifically want to run without embeddings.

**Important persistence limitation:** tickets created or resolved through the app are stored only in
process memory. They disappear when the service restarts and are not shared across instances. A
single-instance setting is suitable only for a demo; before production or multiple instances, move
ticket storage to a durable shared database.

**Live demo (AWS EC2):** [http://3.93.38.197:8000/](http://3.93.38.197:8000/)

This demo uses HTTP and has no login; do not enter confidential data. The address may change if the EC2
instance is stopped and restarted without an Elastic IP.

**Environment variables** (all optional)

| Variable | Default | Meaning |
|---|---|---|
| `SIMILARITY_MODE` | `hybrid` | `hybrid` (keywords + embeddings) or `lexical` (keywords only, no model loaded) |
| `TICKETS_PATH` | `data/tickets.json` | Historical tickets indexed at startup |
| `EXAMPLES_PATH` | `data/new_tickets_example.json` | Samples for the **Generate sample** button |
| `STATIC_DIR` | `frontend/dist` | Built UI served at `/` |
| `EMBEDDING_MODEL` | `BAAI/bge-small-en-v1.5` | Any fastembed text model |
| `MODEL_CACHE_DIR` | `.cache/fastembed` | Where the model is stored |
| `SEMANTIC_FLOOR` | `0.6` | Raw cosine at or below this counts as 0 meaning-similarity |
| `FUSION_WEIGHT` | `0.5` | `score = w·semantic + (1−w)·lexical` |
| `HYBRID_STRONG` / `HYBRID_POSSIBLE` | `0.40` / `0.15` | Band thresholds in hybrid mode |
| `LEXICAL_STRONG` / `LEXICAL_POSSIBLE` | `0.35` / `0.15` | Band thresholds in lexical mode |
| `TIE_MARGIN` | `0.02` | Strong results this close to the last one shown are shown too |
| `GROUP_SIMILARITY_HYBRID` / `_LEXICAL` | `0.85` / `0.25` | Resolution similarity at which two tickets count as one fix |
| `PORT` | `8080` (Docker) | Port the container listens on |

## How the result is shown

Every create or search returns a **banner** plus result cards. **Each card is one distinct fix**, shown
through its best-matching ticket. The UI asks for 3 cards (`top_k`; the API accepts 1–10):

| Banner / band | Rule (hybrid / lexical) | What the agent sees |
|---|---|---|
| **Strong match found** | top score ≥ 0.40 / 0.35 | Green banner; the resolution is the first thing on each card |
| **No confident match** | top score below Strong | Amber banner. Results above the Possible line appear greyed as *Possible (loosely related)* |
| *(hidden)* | score < 0.15 | Not shown at all |

Each card also shows the score, the **matched terms** (why it matched), tags, category, date and the original ticket.

### Not tied vs tied

**When the scores are not tied (the normal case):**

- You get **up to 3 cards**, best first. Fewer if fewer tickets pass the Possible line (NT-3 shows 2).
- If more cards are above the Possible line, a **Show N more** button fetches them (up to 10 in total).
  Example: `dashboard` shows 3 cards and **Show 3 more**, and clicking it shows 6.

**When the scores are tied** (the cut after card 3 would fall between equal scores):

| Situation | What the agent sees |
|---|---|
| Tied tickets were **fixed the same way** | They collapse into **one card**, marked ×N, with *"Fix used in N tickets"* listing the others |
| Tied tickets were **fixed differently** | One card per fix. If two or more are Strong, an orange note: *"2 different fixes have been used for this problem"* |
| More tied **different** fixes than 3 | The list grows past 3 until the tie ends (up to **10 cards**), with *"Nothing tied was hidden"* |
| More than 10 tied fixes | 10 cards, plus *"N more weaker matches not shown"*. Counted, never dropped silently |

"Tied" means within **0.02** when the cut falls among Strong cards. Among weak Possible hints, only exactly
equal scores count as tied; near-equal hints go behind **Show N more** instead. The reasons for these choices
are in SOLUTION_DESIGN §3.2. On the 40 real tickets nothing is ever tied or merged; scenario D and the
demo cases create tied tickets on purpose.

---

## Testing: the three demo scenarios

The demo answers three questions: **what happens when a similar ticket already exists, when a new kind of
ticket comes in that has no match, and when that new ticket is later resolved.** Scores are measured
(hybrid / lexical-only). Every row below is an automated test in `tests/test_scenarios.py`.

### Scenario A: a similar ticket already exists → show it and its fix

| Step | Action | Expected result |
|---|---|---|
| A1 | **New ticket → Generate sample** NT-3 "Getting charged twice this month" → **Create** | Saved as `N-000x` (open). **Strong match found**. #1 **T-1303** "Charged twice for the same billing cycle" (0.64 / 0.49) with its resolution: *refunded the duplicate, idempotency keys added to retries* |
| A2 | **Generate sample** NT-2 "Chart shows nothing for the revenue tab" | **T-1201** #1 although it says "blank", not "nothing". Hybrid lifts it from 0.42 to **0.59** |
| A3 | Paste T-1303's own subject and description | T-1303 #1 (0.92 / 0.89), Strong |
| A4 | **Generate sample** NT-1 "password reset email never arrives" | T-1001 #1 (0.54 / 0.58), Strong. **Talking point:** T-1001 shares the words but had a different cause (password *rejected*), so the agent must read the resolution. T-1403 (report email stopped arriving) scores ≈ 0.13 in both modes, below the Possible line (0.15), so it isn't shown |
| A5 | **Search history** tab: `SAML login blank` | T-1002 #1 (0.34), matched terms `blank`, `login`, `saml`. Short queries land in *Possible*, not Strong. Nothing is saved |

**Pass criteria:** the correct ticket is #1 with its resolution visible, in < 500 ms (measured: ~9 ms).

### Scenario B: a new kind of ticket, no good match → say so honestly

| Step | Action | Expected result |
|---|---|---|
| B1 | **Generate sample** NT-4 "Our data warehouse integration with Snowflake is failing" → **Create** | **No confident match**. T-1105 (0.27), T-1101 (0.23), T-1102 (0.17), all integration failures, shown greyed as *Possible (loosely related)* |
| B2 | **Search** `what's the weather in Delhi` | **No confident match**, zero cards |
| B3 | **Search** `the a is it` (only stop words) | **No confident match**, zero cards, no crash |

**Pass criteria:** never present an unrelated ticket as a confident match. The starter scorer can't do this.
Its Snowflake score (0.20) is too close to real matches (0.31) to separate them with any threshold.

### Scenario C: the new ticket gets resolved → the next one finds it

| Step | Action | Expected result |
|---|---|---|
| C1 | Open **Resolve N-000x** under the results (or the **Tickets** tab) and enter: "Snowflake network policy blocked our egress IPs; customer allow-listed them" | Status → `resolved`. The header's indexed count goes from 40 to 41 |
| C2 | **New ticket** "Snowflake sync keeps failing with a connection error" | **Strong match found**: #1 is the ticket resolved in C1 (0.48 / 0.41), showing the fix from C1 |
| C3 | Restart with `SIMILARITY_MODE=lexical`, repeat A1 and B1 | Same banners. The product works with AI switched off |

**Pass criteria:** knowledge from a brand-new problem is reused the next time it appears.

### Scenario D: many tickets tie → no answer is hidden (`tests/test_ties_and_grouping.py`)

| ID | Setup | Expected result |
|---|---|---|
| T-1 | 10 past tickets, identical score, **same fix** | **One card**, `group_size` 10. The newest is shown; the other 9 are listed under "Fix used in 10 tickets" |
| T-2 | 10 tied tickets, **two fixes** (7 + 3) | **Two cards** (×7 and ×3), both Strong. UI warns "2 different fixes" |
| T-3 | 10 tied tickets, **10 different fixes**, `top_k=3` | **All 10 shown** (`tie_extended: true`), nothing hidden |
| T-4 | 12 tied, all different | 10 shown (the cap), `more_available: 2`. Counted, never dropped silently |
| T-5 | Clearly different scores | Exactly `top_k` cards; the rest counted in `more_available` |
| T-6 | Cut-off rule (unit test) | Strong near-tie (≤ 0.02) extends; 0.03 gap doesn't; Possible near-tie doesn't, exact tie does; cap 10 |
| T-7 | Same fix reworded + a different fix (pre-authorisation hold), both modes | Reworded pair groups (×2); the different fix stays separate |
| T-8 | NT-1 … NT-4 on the real data, both modes | Nothing merged (the 40 real fixes are all different); no tie extension |
| T-9 | Create "charged twice", resolve it with T-1303's fix reworded, search again | One card ×2: the new ticket and T-1303 together |

**Pass criteria:** when the score can't separate tickets, the agent still sees every distinct fix.

---

## Manual demo cases (`scripts/demo_cases.py`)

These are the same checks as above, run by hand against a live server, so you can watch them in the UI too.
Start a server (any port), then in a second terminal:

```powershell
uv run python scripts/demo_cases.py                          # server on http://127.0.0.1:8000
uv run python scripts/demo_cases.py http://127.0.0.1:8080    # or another port
```

Cases 3–6 create and resolve identical tickets through the API, because the 40 real tickets never tie. That
changes the server's in-memory state, so the script needs a **freshly started server**. If tickets were
already created on it (by you, or an earlier run), it stops and asks you to restart rather than report wrong
counts. Use a separate server for it (see *Demo setup*). After it runs, paste each subject into **Search
history** to see the same result on screen.

Measured output (hybrid mode, 8/8 PASS):

| Case | Tied? | Search (paste into the UI) | Result |
|---|---|---|---|
| 1 | Not tied | New ticket → Generate sample NT-3 | Strong, #1 T-1303 (0.64) + T-1304 as Possible. **2 cards**: only 2 pass the Possible line |
| 2 | Not tied | `dashboard` | **3 cards** + **Show 3 more**; with top 10 → **6 cards** |
| 3 | Tied, 1 fix | `Weekly KPI digest email arrives twice every Monday` | **One card ×5** (0.98), plus one weak Possible hint (T-1403) |
| 4 | Tied, 2 fixes | `Heatmap widget colours are inverted after switching theme` | **Two cards ×4 and ×2**, both Strong + "2 different fixes" warning |
| 5 | Tied, 10 fixes | `Workspace logo upload fails saying file is too large` | **10 cards** (0.985 each) although 3 were asked + "Nothing tied was hidden" |
| 6 | Tied, 12 fixes | `Custom domain certificate stuck in pending state` | **10 cards** (the cap) + "2 more weaker matches not shown" |
| 7 | — | New ticket → Generate sample NT-4; search `what's the weather in Delhi` | Snowflake: **No confident match**, 3 greyed Possible hints (best 0.27). Weather: zero cards |
| 8 | — | Create with both fields empty | Red message. API: empty → 422, `top_k` 11 → 422, resolve T-1001 → 409, unknown ID → 404 |

The script exits with code 1 if any case fails.

---

## Results

### Retrieval quality (`uv run python eval/run_eval.py`)

23 labelled queries: NT-1…NT-4, 15 paraphrases of past tickets written in different words, and 4 off-topic queries.

| Scorer | Recall@3 | MRR | Strong hits | No-match correct | False Strong | Margin* | Misses |
|---|---|---|---|---|---|---|---|
| Starter keyword overlap | 1.00 | 1.00 | n/a | n/a (always shows 3) | n/a | **−0.44** | – |
| TF-IDF only | 0.94 | 0.94 | 3/3 | 5/5 | 0 | 0.16 | P-04 |
| Embeddings only | 1.00 | 1.00 | n/a | n/a | n/a | 0.08 | – |
| **Hybrid (default settings)** | **1.00** | **1.00** | **3/3** | **5/5** | **0** | **0.27** | – |

\*Margin = the weakest true Strong match's score minus the best-scoring "no match" query. A negative margin means no
threshold can separate them. Every scorer *ranks* well on this small set. The difference is whether
it can tell "we solved this" from "this is new", and hybrid has the widest gap. P-04 ("app keeps logging me
out") shares no keywords with T-1005 ("session expires too quickly"), and only the embeddings find it.
The `--sweep` option grid-searches floor/weight/thresholds. The best setting found (margin 0.29) is
within noise of the defaults, so the defaults stay. With 23 queries this is a sanity check, not a calibration.

### Speed and scale (`uv run python eval/bench.py 50000`, laptop CPU)

| Index size | Build at startup | Search p50 | Search p95 |
|---|---|---|---|
| 40 tickets (live server, hybrid) | < 1 s after model load | 9 ms | 11 ms |
| 50,000 synthetic tickets (incl. grouping) | 7 s (vectors precomputed) | 14 ms | ~50 ms |

Peak memory during the 50k build: ~430 MB (ticket and resolution vectors). The 50k p95 tail was the same with
grouping switched off: it's laptop noise. The grouping step itself takes ~2 ms. The target is < 500 ms p95, so there is ample headroom.
(On Windows, call `127.0.0.1`, not `localhost`: `localhost` tries IPv6 first and adds ~200 ms per request.)

---

## Full test checklist

`uv run pytest` runs all of it (78 tests, ~9 s; the hybrid tests are skipped if the model can't load).

### Create, resolve and search API (`tests/test_api.py`)

| ID | Case | Expected |
|---|---|---|
| C-1 | `POST /api/tickets` with a valid body | 201; ID `N-0001`, `N-0002`…, status `open`, `similar` block in the same response |
| C-2 | A created (open) ticket | Never returned by a search: only resolved tickets are matched |
| C-3 | Two identical tickets created | Two separate IDs; neither matches the other while open |
| C-4 | Resolve with empty or whitespace-only notes | 422 |
| C-5 | Resolve a ticket twice, or resolve a historical `T-` ticket | 409 Conflict |
| C-6 | Resolve an unknown ID | 404 |
| C-7 | 20 searches and 5 resolves at the same time | All 200; index ends at exactly 45 (snapshot swap, no half-built index) |
| C-8 | Container restart | Created tickets are gone; the 40 historical ones are intact (by design, A11) |

### Retrieval quality (`tests/test_scenarios.py`)

| ID | Case | Expected |
|---|---|---|
| R-1 | NT-1 … NT-4, both modes | As in scenarios A and B |
| R-2 | Paraphrases (`eval/labels.json`) | Hybrid Recall@3 = 1.00 (≥ 0.8 required) |
| R-3 | Exact technical words ("429 errors from API" → T-1702; "SAML" → T-1002) | Correct ticket #1 |
| R-4 | Same text, different casing or punctuation | Identical results |

### Input validation and edge cases (`tests/test_api.py`)

| ID | Case | Expected |
|---|---|---|
| E-1 | Empty or whitespace-only subject **and** description | 422 "Provide a subject or a description" |
| E-2 | Subject only, or description only | Works with whichever is present |
| E-3 | Input over 5,000 characters | Cut to 5,000 and still answered |
| E-4 | `<script>` in input | Stored and returned as plain text; React renders it escaped, never executed |
| E-5 | Emoji, French, Japanese | 200, no crash ("No confident match": English only) |
| E-6 | Misspelling ("pasword resett") | **Not matched** in either mode: TF-IDF misses it and the embedding score falls below the floor. Known limitation |
| E-7 | `top_k` = 0, 11, −1, or `"abc"` | 422 |
| E-8 | Tied scores | Order: score, then newest `created_at`, then ID |
| E-9 | `GET /api/tickets/T-9999` | 404 |

### Data loading (`tests/test_engine_and_data.py`)

| ID | Case | Expected |
|---|---|---|
| D-1 | Missing date, bad date, no text, or not an object | Skipped and logged; the rest load |
| D-2 | `status ≠ resolved` | Not indexed |
| D-3 | `tags` missing or `null` | Treated as empty |
| D-4 | Duplicate `ticket_id` | Last one wins, with a warning |
| D-5 | JSON root is a list | Accepted |
| D-6 | Empty history, or missing file | App starts; queries return "No confident match"; resolving still works |

### Modes, operations and scale

| ID | Case | Expected |
|---|---|---|
| O-1 | `SIMILARITY_MODE=lexical` | Model never called; `/healthz` reports `lexical` |
| O-2 | Embedding model fails to load | Falls back to lexical; `/healthz` shows `requested_mode: hybrid`, `mode: lexical` |
| O-3 | 50k tickets | p95 ~50 ms (see Results) |
| O-4 | Concurrent requests | Covered by C-7 |
| O-5 | App Runner cold start | Model baked into the image at build time; no download |
| O-6 | Secrets | `.env` is git-ignored and Docker-ignored; no keys are needed at all |

---

## Not handled yet / known limitations

- **In-memory store:** created and resolved tickets are lost on restart, and the app must run as a single instance.
- **Resolve cost grows with history:** each resolve re-fits TF-IDF over all tickets. That's instant at 40 and
  several seconds at 50k. At that size: append the embedding immediately, rebuild TF-IDF in the background (§7 of the design).
- **Misspellings** aren't matched (E-6). Character n-grams or a spell-corrector would fix this.
- **Short queries** (2–3 words) rank correctly but rarely reach Strong, because there's less text to match.
- **Similar words ≠ same root cause** (scenario A4): the agent still has to read the resolution.
- No live helpdesk integration, agent login, PII redaction, multilingual support or per-customer isolation.
- **Grouping threshold** is calibrated on 40 fixes plus a few rewordings. T-1104 and T-1401 score 0.80 because
  they share a root cause ("applied the same buffer fix") but are kept apart at 0.85. That's deliberate: a
  wrong merge hides an answer, a missed merge only shows one extra card.
- Thresholds are calibrated on 40 tickets and 23 labelled queries. They need re-tuning on real data and agent feedback.
