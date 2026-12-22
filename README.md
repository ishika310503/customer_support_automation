<div align="center">

# SupportPilot · AI Customer Support Automation Platform

**Classifies, prioritises and answers customer support tickets with an LLM and RAG, and hands off to human agents when it should.**

![Python](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-pgvector-4169E1?logo=postgresql&logoColor=white)
![Redis](https://img.shields.io/badge/Redis-arq%20queue-DC382D?logo=redis&logoColor=white)
![LLM](https://img.shields.io/badge/LLM-Claude%20%7C%20Gemini-D97757)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)
![Tests](https://img.shields.io/badge/tests-pytest-0A9EDC?logo=pytest&logoColor=white)

![Analytics dashboard](docs/screenshots/dashboard.png)

</div>

## What it does

A customer writes in. Within seconds the platform:

1. **Classifies** the ticket: category, priority, sentiment, language and a one-line summary (LLM with a JSON-schema output).
2. **Applies guardrails**: deterministic rules raise priority on words like *outage* or *refund* and on angry sentiment. They can never lower it.
3. **Decides whether a human must handle it**: urgent tickets, account actions such as refunds, and explicit "talk to a human" requests skip the AI.
4. **Retrieves** the most relevant knowledge-base chunks with vector search in PostgreSQL (**pgvector**).
5. **Drafts a grounded reply** using those articles, the conversation so far (**Redis memory**) and the customer's earlier tickets.
6. **Checks its own confidence**: weak or uncertain answers go to the **human handoff queue** instead of the customer.

Everything runs in a **background worker**, and an **analytics dashboard** tracks AI resolution rate, handoff rate, response times and SLA breaches.

## Screenshots

| Agent inbox | Customer chat |
|---|---|
| ![Agent inbox](docs/screenshots/inbox.png) | ![Customer chat](docs/screenshots/chat.png) |
| **Take over handed-off tickets.** Shows the AI summary, priority and SLA, plus the full conversation with the article sources each AI reply used. | **Try it as a customer.** Five built-in scenarios each exercise a different path: knowledge-base answer, urgent outage, angry refund, human request. |

| Knowledge base |
|---|
| ![Knowledge base](docs/screenshots/knowledge.png) |
| **Manage RAG content.** Add articles (chunked and embedded in the background) and test retrieval with similarity scores. |

## Architecture

```mermaid
flowchart LR
    C[Customer<br/>chat / API] -->|POST /api/tickets| API[FastAPI]
    A[Agent inbox] --> API
    D[Dashboard] -->|/api/analytics| API
    API --> PG[(PostgreSQL<br/>+ pgvector)]
    API --> R[(Redis<br/>memory · cache · queue)]
    R -->|arq jobs| W[Background worker]
    W -->|classify + reply| LLM[Claude API]
    W -->|embed| E[Embeddings<br/>Voyage / local]
    W -->|vector search| PG
    W -->|handoff| PG
    W -. cron .-> S[SLA escalation<br/>auto-resolve]
```

**Ticket lifecycle:** `open → ai_responded → resolved`, or `open → awaiting_human → human_assigned → resolved`.
A customer reply re-opens a resolved ticket. Once a person owns a ticket, the AI stays out of it.

## Engineering highlights

- **Structured LLM output.** Classification and replies use JSON-schema-constrained output, then go through validation, so the pipeline never parses free text ([`llm.py`](app/services/llm.py)).
- **Fails safe.** If the LLM is down or refuses, a keyword classifier takes over and the ticket goes to a person. A customer never gets an unvetted guess.
- **Hybrid decision-making.** Deterministic guardrails sit on top of the model: priority rules, pre-reply handoff checks and post-reply confidence thresholds ([`handoff.py`](app/services/handoff.py)).
- **Two-tier memory.** Recent turns live in a Redis list with a TTL and are rebuilt from PostgreSQL on a cache miss, and the customer's past tickets add cross-conversation context ([`memory.py`](app/services/memory.py)).
- **RAG with source attribution.** The model reports which articles it used, and the inbox shows them under each reply ([`rag.py`](app/services/rag.py)).
- **Idempotent background jobs.** The worker only replies when the customer spoke last, so job retries never send duplicate answers ([`support_agent.py`](app/services/support_agent.py)).
- **Scheduled jobs.** SLA breach escalation every 5 minutes, and stale AI-answered tickets auto-resolve ([`worker.py`](app/worker.py)).
- **Dependency-free frontend.** Hand-written HTML, CSS and SVG charts with no build step, plus dark mode, hover tooltips and an accessible table view.
- **Tested without infrastructure.** The unit tests use fakes, so they need no database, Redis or API key.

## Tech stack

| Layer | Technology |
|---|---|
| API | FastAPI, Uvicorn, Pydantic |
| Database | PostgreSQL 16 + pgvector, SQLAlchemy 2 (async) / asyncpg |
| Cache, memory, queue | Redis 7, arq |
| LLM | Pluggable: Claude Opus 5.5 (`anthropic` SDK) or Google Gemini (`google-genai` SDK) |
| Embeddings | Gemini or Voyage AI, or a built-in local hashing embedder for offline development |
| Frontend | Vanilla HTML, CSS and JS, SVG charts |
| Ops and testing | Docker Compose, pytest |

## Quick start

```bash
git clone https://github.com/ishika310503/customer_support_automation.git
cd customer_support_automation
cp .env.example .env            # set LLM_PROVIDER and its API key (see below)
docker compose up --build       # postgres, redis, api, worker
python scripts/seed.py          # sample knowledge base + demo tickets
```

Then open:

| Page | URL |
|---|---|
| Dashboard | http://localhost:8000/dashboard |
| Agent inbox | http://localhost:8000/inbox |
| Customer chat | http://localhost:8000/chat |
| Knowledge base | http://localhost:8000/knowledge |
| API docs (Swagger) | http://localhost:8000/docs |

### Choosing an LLM provider

| Provider | `.env` settings | Notes |
|---|---|---|
| **Gemini** (free tier) | `LLM_PROVIDER=gemini`, `GEMINI_API_KEY=…`, `EMBEDDING_PROVIDER=gemini`, `EMBEDDING_DIM=768` | Get a key at https://aistudio.google.com/apikey. The free tier has low rate limits (the client backs off and retries). Google may use free-tier data to improve its products, so use demo data only. |
| **Claude** | `LLM_PROVIDER=claude`, `ANTHROPIC_API_KEY=…` | Uses Claude Opus 5.5 with server-side refusal fallback |

Both providers sit behind the same small interface ([`llm.py`](app/services/llm.py), [`llm_gemini.py`](app/services/llm_gemini.py)), so the rest of the pipeline doesn't change.

### Switching embeddings

Embedding vectors from different models (or sizes) can't be mixed. After changing `EMBEDDING_PROVIDER` or `EMBEDDING_DIM`, drop the vectors table and re-index:

```bash
docker compose exec postgres psql -U support -c "DROP TABLE kb_chunks;"
docker compose up -d --force-recreate api worker       # recreates the table with the new size
curl -X POST localhost:8000/api/knowledge/reindex      # re-embeds every article in the background
```

> Without an API key the platform still runs: classification falls back to keyword rules and every ticket goes to the human queue.

### Local development

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
docker compose up -d postgres redis
uvicorn app.main:app --reload          # API + UI
arq app.worker.WorkerSettings          # worker (second terminal)
pytest                                 # unit tests
```

## API

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/tickets` | Create a ticket (processed in the background) |
| GET | `/api/tickets` | List tickets (`status`, `priority`, `category`, `customer_email`) |
| GET | `/api/tickets/{id}` | Ticket with its full conversation |
| POST | `/api/tickets/{id}/messages` | Customer follow-up |
| POST | `/api/tickets/{id}/agent-reply` | Reply from a human agent |
| POST | `/api/tickets/{id}/handoff` | Escalate to a human manually |
| POST | `/api/tickets/{id}/resolve` | Resolve (`resolved_by`: ai / human / customer) |
| GET | `/api/handoffs?status=pending` | Handoff queue |
| POST | `/api/handoffs/{id}/claim` | An agent claims a handoff |
| POST/GET | `/api/knowledge` | Add (embedded in the background) / list KB articles |
| DELETE | `/api/knowledge/{id}` | Delete an article |
| POST | `/api/knowledge/reindex` | Re-embed every article |
| GET | `/api/knowledge/search?q=` | Semantic search over the KB |
| GET | `/api/analytics/summary` | Metrics (`?refresh=true` bypasses the cache) |

## Project structure

```
app/
├── main.py              # FastAPI app, routes, static UI
├── worker.py            # arq worker: ticket jobs, KB indexing, cron jobs
├── models.py            # SQLAlchemy models (tickets, messages, handoffs, KB, vectors)
├── api/                 # REST endpoints
├── services/
│   ├── llm.py           # LLM interface + Claude client (structured output, refusals)
│   ├── llm_gemini.py    # Gemini client (JSON schema output, 429 backoff)
│   ├── classifier.py    # classification, priority guardrails, SLA
│   ├── rag.py           # chunking, indexing, vector search
│   ├── embeddings.py    # Gemini / Voyage / local embedders
│   ├── memory.py        # Redis + Postgres conversation memory
│   ├── handoff.py       # handoff rules and queue
│   ├── support_agent.py # orchestrates one support turn
│   └── analytics.py     # metrics aggregation + Redis cache
└── static/              # dashboard, inbox, chat, knowledge base UI
scripts/seed.py          # demo data
tests/                   # pytest suite
```

## Configuration

Every setting is in [`app/config.py`](app/config.py) and can be overridden from `.env`. The main ones:

| Setting | Default | Purpose |
|---|---|---|
| `LLM_PROVIDER` | `claude` | `claude` or `gemini` |
| `ANTHROPIC_MODEL` / `GEMINI_MODEL` | `claude-opus-5-5` / `gemini-3.5-flash-lite` | Model used for classification and replies |
| `CLASSIFICATION_EFFORT` / `REPLY_EFFORT` | `low` / `medium` | How much reasoning each step uses |
| `ENABLE_REFUSAL_FALLBACK` | `true` | Re-run a refused request on a fallback model (Claude API only) |
| `EMBEDDING_PROVIDER` | `hashing` | `gemini` or `voyage` for production-quality retrieval |
| `HANDOFF_CONFIDENCE_THRESHOLD` | `0.6` | Replies below this go to a human |
| `RAG_TOP_K` / `RAG_MIN_SCORE` | `4` / `0.05` | How many chunks to retrieve, and the minimum similarity |

## Roadmap

- [ ] Authentication and roles for customers, agents and admins
- [ ] Alembic migrations
- [ ] Email and Slack channel integrations
- [ ] Evaluation set for classification and reply quality
- [ ] CSAT feedback on AI replies
- [ ] HNSW index for large knowledge bases

## Author

**Ishika Gupta** · Backend engineer (Python, FastAPI, LLM systems)

[![GitHub](https://img.shields.io/badge/GitHub-ishika310503-181717?logo=github)](https://github.com/ishika310503)

If you find this project useful, a ⭐ on the repo is appreciated.
