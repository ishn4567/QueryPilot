# QueryPilot

<h3>Ask anything. Trust everything.</h3>


QueryPilot is a multi-agent Text-to-SQL application built with LangGraph and FastAPI. Type or speak a question about your data. QueryPilot generates SQL, runs it and explains the result. In Deep and Compare modes, you can also inspect charts, assumptions and a confidence score from 0 to 100.

<!-- DEMO GIF GOES HERE
     Record a screen capture, save it as docs/images/demo.gif, then uncomment:
<div align="center">
<img src="docs/images/demo.gif" alt="QueryPilot demo" width="85%"/>
</div>
-->

---

The problem this solves
-----------------------

Suppose you ask, “What were sales last month?” If the SQL leaves out the date filter, the database returns sales for every month. The query runs successfully, and the total may look reasonable enough to end up in a report.

This is why QueryPilot checks both whether the SQL ran and whether the result answers the question.

The full workflow has ten stages. A database error can trigger a rewrite. In Deep and Compare modes, a separate review can also trigger a rewrite if the result misses part of the question.

---

Try these
---------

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

Features
--------

| | Feature | What it does |
|---|---|---|
| 1 | **Natural language → SQL** | Plain English in, structured data out. GPT-OSS 120B via Groq. |
| 2 | **Self-correcting queries** | Broken SQL gets diagnosed and rewritten automatically, up to 2 retries, with no user intervention. |
| 3 | **Trust Trace** | A collapsible timeline of all 10 agents' decisions, rendered in the UI. |
| 4 | **Confidence scoring** | 0–100 with itemised deductions for risky assumptions, retries, and thin result sets. |
| 5 | **Three analysis modes** | Quick for speed, Deep for rigour, Compare for deltas. |
| 6 | **Semantic layer** | A metric dictionary so "revenue" and "churn" always resolve to the same SQL expression. |
| 7 | **Multi-source** | Several databases or CSVs in one conversation. |
| 8 | **Auto visualisation** | Chart type picked from the result shape — bar, line, pie, scatter. |
| 9 | **Follow-up suggestions** | Three contextual next questions after every answer. |
| 10 | **API key rotation** | A pool of Groq keys with automatic failover when one hits its rate limit. |
| 11 | **Credential masking** | Connection strings are masked before storage or display. Nothing leaks into responses or logs. |
| 12 | **CSV export** | Download any result straight from the chat. |
| 13 | **Browser-native voice** | Web Speech API for STT, `speechSynthesis` for TTS. No external service, no key, no audio leaving the device. |
| 14 | **Mobile-first UI** | Dedicated mobile layout with bottom nav — chat, sources, and trust trace all work on a phone. |

---

Architecture
------------

<div align="center">
<img src="docs/images/imag1.png" alt="QueryPilot system architecture" width="90%"/>
<br/><i>Multi-agent pipeline with the self-correction loop</i>
</div>

LangGraph connects ten stages in a workflow. Each stage reads the shared state, performs one task and passes its output to the next stage. Conditional routes send a query back for correction when execution or verification fails.

The selected mode determines which stages run.

<div align="center">
<img src="docs/images/Modes.png" alt="Pipeline depth per mode" width="90%"/>
</div>

---

The agents
----------

<h3>1. Semantic Agent</h3>

`backend/agents/semantic_agent.py`

Before writing SQL, the agent identifies the type of analysis (`lookup`, `aggregation`, `ranking`, `comparison`, `trend`). It compares the schemas of connected sources to find the relevant data. The Metric Dictionary translates business terms into SQL expressions (`revenue` → `SUM(amount)`, `churn` → `COUNT WHERE status = 'churned'`). The agent then rewrites the question as a precise instruction for the SQL generator.

It also flags assumptions as SAFE, RISKY, or UNKNOWN — things like *assuming "last month" means the previous calendar month*.

This extra model call helps resolve questions like “What are our top products?” Ranking by units sold can give a different answer from ranking by revenue.

<h3>2. Assumptions Auditor</h3>

`backend/agents/assumptions_auditor.py` — *Deep and Compare only*

The auditor reviews each assumption flagged by the Semantic Agent, assigns a category and suggests how to handle risky assumptions. It summarises the overall risk as LOW, MEDIUM or HIGH. The confidence scorer uses the individual risk labels to calculate deductions.

For example, “this year” could mean a calendar year or a financial year. Terms like “active users” and “best region” also need a clear definition before the query runs.

<h3>3. Coder Agent</h3>

`backend/agents/coder_agent.py`

The agent writes SQL for the selected database. For example, it can use `DATE_TRUNC` in PostgreSQL, `DATE_FORMAT` in MySQL, `strftime` in SQLite and `TRY_CAST` in DuckDB.

Strategy shifts by mode: Quick does a direct `SELECT` with `LIMIT`, Deep adds helper metrics like `percentage_share`, Compare builds CTEs computing `delta_percentage` across periods or groups.

<h3>4. Executor</h3>

`backend/agents/graph.py` → `_execute_node`

Routes to SQLAlchemy for relational databases, DuckDB for in-memory CSV and Excel. Returns `columns`, `rows`, `row_count`, and an `error` field. Capped at 500 rows. On failure, the error text goes into state for the Self-Corrector rather than bubbling up to the user.

<h3>5. Self-Corrector</h3>

`backend/agents/coder_agent.py` → `run_correction()`

This function rewrites a query using feedback from the failed attempt. The self-correcting engine section below explains the retry loop.

<h3>6. Critic Agent</h3>

`backend/agents/critic_agent.py`

The critic checks the result in two ways.

**Structural checks** use rules to check whether the query ran, whether it returned rows and whether any values are null.

**Semantic checks** use a language model to assess whether the result answers the question. Are the values plausible? Does the result have the expected shape, such as a single value for a maximum or multiple rows for a ranking?

An all-time total can pass every structural check even when the user asked about last month. In Deep and Compare modes, the critic can send a mismatch back to the Self-Corrector with a note explaining what went wrong. If the model review fails, the critic can still mark a query as verified based on structural checks alone.

<h3>7. Confidence Scorer</h3>

`backend/agents/confidence_scorer.py` — *Deep and Compare only*

| Trigger | Points |
|---|---|
| Each RISKY assumption | −15 |
| Each UNKNOWN assumption | −10 |
| A self-correction retry happened | −10 |
| Fewer than 5 rows returned | −5 |

Score and full ledger both render in the Trust Trace. Below 70 triggers a visual warning.

For example, one retry costs 10 points and a three-row result costs another 5. Starting from 100, that leaves 85 before any other deductions. The score helps you decide what to review. It does not estimate the probability that an answer is correct.

<div align="center">
<img src="docs/images/Screenshot%202026-04-12%20at%2015.14.14.png" alt="Confidence score and Trust Trace panel" width="85%"/>
</div>

<h3>8. Narrator Agent</h3>

`backend/agents/narrator_agent.py`

Turns rows into a sentence a non-analyst can use. Quick gives you one line, terminal-headline style. Deep gives 3–4 sentences with figures and context. Compare focuses on growth rates and what drove the change.

Hard rule in the prompt: no mention of SQL, tables, rows, or anything technical. It should read like a colleague answering, not a database reporting. Failures get an honest message about what was tried and what to do next — not a stack trace.

<h3>9. Viz Recommender</h3>

`backend/services/viz_recommender.py` — *Deep and Compare only*

Picks chart type from result shape. Two columns with a time axis wants a line; categorical counts want bars; proportions want a pie.

<h3>10. Follow-up Agent</h3>

`backend/agents/followup_agent.py` — *Deep and Compare only*

Three contextual next questions. People rarely know their second question until they see the first answer.

---

The self-correcting engine
--------------------------

The correction loop handles both database errors and queries that answer the wrong question.

For example, if the database returns `column "amount" does not exist`, the agent can use the schema to look for the correct column and try again.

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

The executor runs the revised query. QueryPilot increments the retry counter in `AgentState`, records the attempt in Trust Trace and factors it into the confidence score.

Two independent triggers feed the same loop:

| Trigger | Source | Field |
|---|---|---|
| Syntax or execution error | The database rejected it | `execution_error` |
| Semantic verification failure | The Critic says it doesn't answer the question | `verification_note` |

The second trigger catches a different kind of mistake. SQL can be valid even when it uses the wrong filter or groups the data by the wrong field.

Both paths share a limit of two retries. You can adjust the limit in the routing conditions in `graph.py`. If execution still fails, the Narrator explains what was attempted and why it failed.

<div align="center">
<img src="docs/images/Screenshot%202026-04-12%20at%2015.28.29.png" alt="Trust Trace showing a self-correction retry" width="80%"/>
<br/><i>Self-correction in the Trust Trace — the Coder rewriting after a failed execution</i>
</div>

---

Voice mode
----------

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

Analysis modes
--------------

| Mode | Depth | LLM calls | Best for |
|---|---|---|---|
| **Quick** | 5 agents — no audit, no viz, no follow-ups | ~3 | Fast lookups and single-sentence answers |
| **Deep** | All 10 | ~7–8 | Full rigour with score, charts, and follow-ups |
| **Compare** | All 10, comparison-tuned prompts | ~7–8 | Period-over-period, group-vs-group |

Toggle sits in the chat input bar. Default is Deep.

---

Tech stack
----------

| Layer | Choice | Why |
|---|---|---|
| Primary LLM | Groq — GPT-OSS 120B | SQL generation and narration, where accuracy matters |
| Support LLM | Groq — GPT-OSS 20B | Scoring, audits, follow-ups — cheap and fast enough |
| Orchestration | LangGraph 1.1+ | DAG with conditional routing for the retry loop |
| Backend | FastAPI | REST under `/api/*`, Swagger at `/docs` |
| File queries | DuckDB | In-memory CSV/Excel, fast enough to feel instant |
| DB queries | SQLAlchemy 2.0 | PostgreSQL, MySQL, SQLite, Turso |
| Frontend | Next.js 14 (App Router) | |
| Charts | Recharts | |
| Voice | Web Speech API + `speechSynthesis` | Browser-native, no keys |
| Deploy | Vercel + Hugging Face Spaces | Both free tier |
| License | Apache 2.0 | |

---

Quick start
-----------

You'll need Python 3.11+, Node 18+, and a [Groq API key](https://console.groq.com). The free tier is plenty.

```bash
git clone https://github.com/ishn4567/QueryPilot.git
cd QueryPilot
cp .env.example .env      # add your GROQ_API_KEYS
```

Backend:

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cd backend && uvicorn main:app --reload
```

Frontend, second terminal:

```bash
cd frontend
npm install
npm run dev
```

http://localhost:3000 for the app, http://localhost:8000/docs for the API.

<h3>Docker</h3>


```bash
docker-compose up --build
```

---

Configuration
-------------

| Variable | Purpose |
|---|---|
| `GROQ_API_KEYS` | Comma-separated pool. Auto-rotates on rate limits — one key works, several work better. |
| `NEXT_PUBLIC_API_URL` | Backend URL. Defaults to `http://localhost:8000`. |
| `TURSO_HOST` | Your Turso hostname, if you're using the seeded cloud DB feature. |

`.env` is gitignored. Keep it that way.

---

Project structure
-----------------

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

Known limitations
-----------------

Being straight about what this doesn't do yet:

- **No cross-database joins.** Multiple sources work in one conversation, but a single SQL statement can't span two databases. Federating through DuckDB with pandas intermediaries is the obvious fix and isn't built.
- **State lives in memory.** `source_store` and `session_store` are dicts. Restart the backend and connected sources are gone. Redis plus a real database is the production answer.
- **Auth is demo-grade.** Stateless UUID tokens, not JWT. Fine locally, not fine exposed.
- **CORS is open** in development. Lock it to your frontend origin before deploying.
- **500-row cap** on results.
- **Model IDs are config, not code.** Groq retired the Llama models this project launched on mid-2026; the app broke until the IDs were changed. They now read from `GROQ_MODEL_FAST` / `GROQ_MODEL_SMART` so the next retirement is an env change. Worth designing for from the start if you depend on a hosted model.

Connection strings and passwords are masked by `utils/masker.py` before anything gets written to a log.

---

Deployment
----------

There's no hosted demo. Free-tier hosting for a container this size got materially worse through 2026 — Hugging Face moved Docker Spaces behind a paywall, Koyeb closed its free tier to new signups after the Mistral acquisition, and the remaining options cold-start for close to a minute, which is a worse first impression than no demo at all.

Running it locally takes about two minutes (see Quick start above). [`DEPLOYMENT_GUIDE.md`](DEPLOYMENT_GUIDE.md) has notes on Vercel and container hosting if you want to put it somewhere.

The `Dockerfile` builds and honours a host-provided `$PORT`, so it will deploy anywhere that takes a container.

---

License
-------

Apache 2.0 — see [LICENSE](LICENSE).
