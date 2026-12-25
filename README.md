# QueryPilot

### Explore data in chat. Check quarterly revenue against the source.

**[Revenue review](docs/revenue-review.md)** is a separate, model-free check for monthly
revenue CSVs. Open [`/review`](http://localhost:3000/review) after [local setup](#quick-start).
No login or API key is needed. Compare two quarters, trace the change by product and region,
and check a reported number. Missing or duplicate monthly entries stop the report. Download
the rule and reuse it on later exports to catch groups that disappear entirely.

The bundled sample shows a **+0.10%** change from Q3 to Q4 2024. Removing one monthly record
and duplicating another leaves the row count unchanged but changes the total. The review
flags both issues. [See the experiment, assumptions, tool choices and alternatives](docs/revenue-review.md).

Chat is for exploration. It produces SQL, a narrative and a trace of model decisions.
An AI review is a second opinion, not proof of correctness. The quarterly check does not
automatically verify arbitrary chat queries. Use non-sensitive data locally.

<!-- DEMO GIF GOES HERE
     Record a screen capture, save it as docs/images/demo.gif, then uncomment:
<div align="center">
<img src="docs/images/demo.gif" alt="QueryPilot demo" width="85%"/>
</div>
-->

---

## The problem this solves

Text-to-SQL demos are easy. You wire an LLM to a schema, ask "what were sales last month," and it works. Then you put it in front of someone who actually needs the number, and it quietly returns the all-time total instead of last month's — no error, no warning, just a confident wrong answer sitting in a slide deck.

That failure mode is the whole reason this exists. A query that runs is not the same as a query that's correct, and a system that can't tell the difference is worse than no system at all, because it's wrong with authority.

QueryPilot assumes it will be wrong sometimes and builds around that. Chat can retry after SQL errors or an adverse model review. Revenue review instead checks a fixed definition against the full input and refuses incomplete comparisons.

---

## Try these

The built-in banking dataset is in `sample_data/` — no setup needed beyond a Groq key.

```
"What are the top 5 spending categories by total amount?"
"Compare Q1 vs Q2 revenue growth this year"
"How many fraud alerts were triggered last month?"
"Show me the loan portfolio breakdown by status"
"Which customer accounts have the highest balance?"
```

Tap the mic and speak instead — it transcribes live and reads the answer back.

---

## Features

| | Feature | What it does |
|---|---|---|
| 1 | **Natural language → SQL** | Plain English in, structured data out. GPT-OSS 120B via Groq. |
| 2 | **Self-correcting queries** | Broken SQL gets diagnosed and rewritten automatically, up to 2 retries, with no user intervention. |
| 3 | **Trust Trace** | A collapsible timeline of all 10 agents' decisions, rendered in the UI. |
| 4 | **Heuristic score** | 0–100 with fixed deductions on reviewed Deep/Compare answers. Not a probability. |
| 5 | **Three analysis modes** | Quick for speed, Deep for additional checks, Compare for deltas. |
| 6 | **Semantic layer** | Prompt guidance for chat; Revenue review uses a fixed definition instead. |
| 7 | **Multi-source** | Several databases or CSVs in one conversation. |
| 8 | **Auto visualisation** | Chart type picked from the result shape — bar, line, pie, scatter. |
| 9 | **Follow-up suggestions** | Three contextual next questions after every answer. |
| 10 | **API key rotation** | A pool of Groq keys with automatic failover when one hits its rate limit. |
| 11 | **Credential masking** | Masked connection labels are available for display. Treat the backend as a local demo, not a secure vault. |
| 12 | **CSV export** | Download any result straight from the chat. |
| 13 | **Browser-native voice** | Web Speech API for STT, `speechSynthesis` for TTS. No external service, no key, no audio leaving the device. |
| 14 | **Mobile-first UI** | Dedicated mobile layout with bottom nav — chat, sources, and trust trace all work on a phone. |

---

## Architecture

<div align="center">
<img src="docs/images/imag1.png" alt="QueryPilot system architecture" width="90%"/>
<br/><i>Multi-agent pipeline with the self-correction loop</i>
</div>

The chat graph uses LangGraph for conditional routing and bounded retries. Revenue review bypasses that graph: the FastAPI route validates the rule, checks the CSV and returns a report or coverage issues.

Pipeline depth adapts to the selected mode:

<div align="center">
<img src="docs/images/Modes.png" alt="Pipeline depth per mode" width="90%"/>
</div>

---

## The agents

### 1. Semantic Agent
`backend/agents/semantic_agent.py`

Runs before any SQL is written, because most NL-to-SQL failures are comprehension failures, not syntax failures. It infers analytical intent (`lookup`, `aggregation`, `ranking`, `comparison`, `trend`), scans connected sources and picks the relevant ones by schema matching, maps business jargon through the Metric Dictionary (`revenue` → `SUM(amount)`, `churn` → `COUNT WHERE status = 'churned'`), and rewrites the question as a precise analytical statement for everything downstream.

It also flags assumptions as SAFE, RISKY, or UNKNOWN — things like *assuming "last month" means the previous calendar month*.

Spending a dedicated LLM call just on interpretation feels wasteful until you watch the alternative get "our top products" wrong in a way nobody catches for three weeks.

### 2. Assumptions Auditor
`backend/agents/assumptions_auditor.py` — *Deep and Compare only*

Takes what the Semantic Agent flagged and audits it properly. Each assumption gets a category, a mitigation strategy if it's risky, and the whole set rolls up into a LOW / MEDIUM / HIGH risk rating that feeds directly into the confidence deductions.

Business questions are full of buried ambiguity — "this year," "active users," "our best region." Surfacing that *before* querying is the difference between a wrong answer and a flagged one.

### 3. Coder Agent
`backend/agents/coder_agent.py`

Dialect-aware SQL generation across PostgreSQL, MySQL, SQLite, and DuckDB. Each dialect carries its own rules — `DATE_TRUNC` for Postgres, `DATE_FORMAT` for MySQL, `strftime` for SQLite, `TRY_CAST` for DuckDB — because generic SQL breaks the moment you touch dates.

Strategy shifts by mode: Quick does a direct `SELECT` with `LIMIT`, Deep adds helper metrics like `percentage_share`, Compare builds CTEs computing `delta_percentage` across periods or groups.

### 4. Executor
`backend/agents/graph.py` → `_execute_node`

Routes to SQLAlchemy for relational databases, DuckDB for in-memory CSV and Excel. Returns `columns`, `rows`, `row_count`, and an `error` field. Capped at 500 rows. On failure, the error text goes into state for the Self-Corrector rather than bubbling up to the user.

### 5. Self-Corrector
`backend/agents/coder_agent.py` → `run_correction()`

The self-healing core. Detailed below.

### 6. Critic Agent
`backend/agents/critic_agent.py`

Two layers, deliberately.

**Structural** (rule-based, no LLM): did it execute, are there nulls, did it return any rows at all.

**Semantic** (LLM-powered): does this result actually answer the question that was asked? Are the values in a plausible range? Is the shape right — one value for "highest X," multiple rows for a ranking?

The second layer is the one that matters. A query returning the all-time total when you asked about last month executes perfectly and is completely wrong. Structural checks will never catch that. When semantic verification fails in Deep or Compare mode, the pipeline routes back to the Self-Corrector with the verification note attached — so the retry has context about *why* it was wrong, not just that it failed.

### 7. Confidence Scorer (heuristic only)
`backend/agents/confidence_scorer.py` — *Deep and Compare only*

| Trigger | Points |
|---|---|
| Each RISKY assumption | −15 |
| Each UNKNOWN assumption | −10 |
| A self-correction retry happened | −10 |
| Fewer than 5 rows returned | −5 |

A failed, unavailable or malformed AI review cannot mark a result as reviewed. Empty, null-containing, failed or explicitly truncated results do not pass. When the review passes, the score and deductions appear in the trace; no scoring model is called.

The deductions are visible on purpose. For example, one retry and three result rows give 85/100 if there are no flagged assumptions. A high score cannot detect every wrong filter, join or business definition.

<div align="center">
<img src="docs/images/Screenshot%202026-04-12%20at%2015.14.14.png" alt="Confidence score and Trust Trace panel" width="85%"/>
</div>

### 8. Narrator Agent
`backend/agents/narrator_agent.py`

Turns rows into a sentence a non-analyst can use. Quick gives you one line, terminal-headline style. Deep gives 3–4 sentences with figures and context. Compare focuses on growth rates and what drove the change.

Hard rule in the prompt: no mention of SQL, tables, rows, or anything technical. It should read like a colleague answering, not a database reporting. Failures get an honest message about what was tried and what to do next — not a stack trace.

### 9. Viz Recommender
`backend/services/viz_recommender.py` — *Deep and Compare only*

Picks chart type from result shape. Two columns with a time axis wants a line; categorical counts want bars; proportions want a pie.

### 10. Follow-up Agent
`backend/agents/followup_agent.py` — *Deep and Compare only*

Three contextual next questions. People rarely know their second question until they see the first answer.

---

## The self-correcting engine

This is the piece I'd point at first.

Most NL-to-SQL systems fail open: SQL breaks, the exception surfaces, and the user gets `column "amount" does not exist` — a message meaningless to the exact person the tool was built for.

<div align="center">
<img src="docs/images/image3.png" alt="Self-correction loop" width="80%"/>
</div>

When correction triggers, `run_correction()` receives four things: the SQL that failed, the database's exact complaint, the full schema, and the dialect rules for the current mode. All four go into the prompt:

```
PREVIOUS SQL FAILED - fix it:
Failed SQL: SELECT amount FROM sales GROUP BY month
Error message: column "amount" does not exist
Rewrite the SQL to avoid this error.
```

The rewrite re-executes. The retry counter increments in `AgentState` and costs points on the confidence score — self-healing shouldn't be free, and you should be able to see that it happened.

Two independent triggers feed the same loop:

| Trigger | Source | Field |
|---|---|---|
| Syntax or execution error | The database rejected it | `execution_error` |
| Semantic verification failure | The Critic says it doesn't answer the question | `verification_note` |

The second trigger is the interesting one. Correcting syntax is table stakes. Correcting a query that ran fine but answered the wrong question requires a separate agent whose entire job is doubting the result.

Retries cap at 2, configurable in `graph.py` routing conditions. After that the Narrator explains what was attempted and why it didn't work, rather than pretending.

<div align="center">
<img src="docs/images/Screenshot%202026-04-12%20at%2015.28.29.png" alt="Trust Trace showing a self-correction retry" width="80%"/>
<br/><i>Self-correction in the Trust Trace — the Coder rewriting after a failed execution</i>
</div>

---

## Voice mode

Entirely browser-native, both directions. No Whisper, no Deepgram, no ElevenLabs.

| Direction | Tech | Behaviour |
|---|---|---|
| **STT** | `SpeechRecognition` / `webkitSpeechRecognition` | Tap the mic, the browser transcribes live and streams interim results into the input. On pause, the final transcript goes to the pipeline exactly as if typed. |
| **TTS** | `window.speechSynthesis` | The narrative gets read back. Auto-read is toggleable and playback is interruptible. |

Transcribed queries pass through `ConfirmationGate.tsx` before executing, so you can fix a misheard word before it becomes a query.

Why it was built this way:

- **Privacy** — audio is processed by the browser and never reaches the backend or any third party.
- **Cost** — zero. No speech API bills, so the free tier stays genuinely free.
- **Latency** — round-trip time is dominated by the agent pipeline, not speech processing.
- **Accessibility** — hands-free querying, and spoken answers for anyone who prefers audio.

Support: full in Chrome, Edge, Brave, and Safari on both desktop and mobile. Firefox does `speechSynthesis` but not `SpeechRecognition` by default. Unsupported browsers just hide the mic button and typed input carries on.

---

## Analysis modes

| Mode | Depth | LLM calls | Best for |
|---|---|---|---|
| **Quick** | 5 agents — no audit, no viz, no follow-ups | ~3 | Fast lookups and single-sentence answers |
| **Deep** | All 10 | varies | Model review, heuristic score, charts, and follow-ups |
| **Compare** | All 10, comparison-tuned prompts | varies | Period-over-period, group-vs-group |

Toggle sits in the chat input bar. Default is Deep.

---

## Tech stack

| Layer | Choice | Why |
|---|---|---|
| Primary LLM | Groq — GPT-OSS 120B | SQL generation and narration, where accuracy matters |
| Support LLM | Groq — GPT-OSS 20B | Interpretation, audits, model review and follow-ups |
| Orchestration | LangGraph 1.1+ | DAG with conditional routing for the retry loop |
| Backend | FastAPI | REST under `/api/*`, Swagger at `/docs` |
| Revenue review | Python CSV, integer cents, Pydantic | Check every expected group, retain source lines and compare exact amounts without model calls |
| File queries | DuckDB | In-memory CSV/Excel, fast enough to feel instant |
| DB queries | SQLAlchemy 2.0 | PostgreSQL, MySQL, SQLite, Turso |
| Frontend | Next.js 14 (App Router) | Reuse the existing UI and API proxy |
| Charts | Recharts | |
| Voice | Web Speech API + `speechSynthesis` | Browser-native, no keys |
| Checks | pytest, Node tests, GitHub Actions | Test offline; no automatic deployment |
| License | Apache 2.0 | |

---

## Quick start

Use Python 3.11+ and Node 24 for the app and test suite. Only chat needs a [Groq API key](https://console.groq.com). For the revenue demo, skip the key entirely.

```bash
git clone https://github.com/ishn4567/QueryPilot.git
cd QueryPilot
# For chat only: set GROQ_API_KEYS in backend/.env (do not commit it).
```

Backend:

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cd backend && uvicorn main:app --reload --host 127.0.0.1
```

Frontend, second terminal:

```bash
cd frontend
npm ci
NEXT_PUBLIC_API_URL=http://127.0.0.1:8000 npm run dev -- --hostname 127.0.0.1
```

Open http://127.0.0.1:3000/review for the sample or http://127.0.0.1:3000 for chat.
API docs: http://127.0.0.1:8000/docs.

### Offline tests

From the repository root with the Python environment activated:

```bash
python -m pytest -q
node --test tests/chat_stream.mjs
(cd frontend && npm run build)
```

Tested locally with Python 3.12 and Node 24. The [checks workflow](.github/workflows/checks.yml)
runs the same checks on pull requests. It does not deploy.

### Docker

```bash
docker-compose up --build
```

---

## Configuration

| Variable | Purpose |
|---|---|
| `GROQ_API_KEYS` | Comma-separated pool. Auto-rotates on rate limits — one key works, several work better. |
| `NEXT_PUBLIC_API_URL` | Backend URL. Defaults to `http://localhost:8000`. |
| `TURSO_HOST` | Your Turso hostname, if you're using the seeded cloud DB feature. |

`.env` is gitignored. Keep it that way.

---

## Project structure

```
backend/
  agents/       semantic, auditor, coder, critic, scorer,
                narrator, followup + graph.py wiring
  routers/      auth, chat, sources, export, voice
  services/     groq_client (key pool), viz_recommender, error_reporter
  middleware/   auth
  utils/        masker.py — strips credentials before logging
frontend/
  app/          auth, sources, chat, history
  components/   TalkButton, VoiceStatusBar, ConfirmationGate,
                AddSourceWizard, OnboardingGuide
  hooks/        useChat, useVoice, useWebSpeech, useAuth, useOnboarding
docs/           architecture notes + diagrams
sample_data/    banking CSVs to try it with
```

---

## Known limitations

Being straight about what this doesn't do yet:

- **No cross-database joins.** Multiple sources work in one conversation, but a single SQL statement can't span two databases. Federating through DuckDB with pandas intermediaries is the obvious fix and isn't built.
- **State lives in memory.** `source_store` and `session_store` are dicts. Restarting the backend drops connected sources. Revenue review instead uses a downloadable rule.
- **Auth is demo-grade.** Stateless UUID tokens, not JWT. Fine locally, not fine exposed.
- **CORS is open** in development. Lock it to your frontend origin before deploying.
- **500-row cap** on chat results. Revenue review reads the full bounded CSV, not chat output.
- **Model IDs are config, not code.** Groq retired the Llama models this project launched on mid-2026; the app broke until the IDs were changed. They now read from `GROQ_MODEL_FAST` / `GROQ_MODEL_SMART` so the next retirement is an env change. Worth designing for from the start if you depend on a hosted model.

Connection configuration can be held in memory. Do not use real credentials with this demo.

---

## Deployment

**Local demo only.** The existing login is not production authentication. Do not expose the backend or use confidential data. The development setup is the tested path for Revenue review; Docker and cloud deployment were not tested.

There's no hosted demo. Free-tier hosting for a container this size got materially worse through 2026 — Hugging Face moved Docker Spaces behind a paywall, Koyeb closed its free tier to new signups after the Mistral acquisition, and the remaining options cold-start for close to a minute, which is a worse first impression than no demo at all.

Running it locally takes about two minutes (see Quick start above). [`DEPLOYMENT_GUIDE.md`](DEPLOYMENT_GUIDE.md) has notes on Vercel and container hosting if you want to put it somewhere.

The `Dockerfile` builds and honours a host-provided `$PORT`, so it will deploy anywhere that takes a container.

---

## License

Apache 2.0 — see [LICENSE](LICENSE).
