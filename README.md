# CreatorOS

An AI-powered content pipeline that researches, writes, plans, and packages YouTube videos end-to-end. Answer six questions, press **Generate**, and a pipeline of eleven specialized agents produces a ready-to-publish video package.

![Frontend pipeline board](docs/frontend-project-board.png)

## How it works

A **React Flow** board lights up in real time as each agent runs — streamed over WebSocket (with SSE and polling fallbacks), so you watch the pipeline work instead of waiting for a spinner.

![Backend live events](docs/backend-live.png)

### The pipeline

Every agent has a typed input/output contract (JSON Schema in [`shared/`](shared/)), and the orchestrator validates each output before passing it downstream:

```mermaid
flowchart LR
    T[Trend] --> P[Planner]
    P --> R[Research]
    R --> C[Competitor]
    C --> S[Script]
    S --> SEO[SEO]
    SEO --> V[Voice]
    V --> V2[Video]
    V2 --> TH[Thumbnail]
    TH --> Q[Quality]
    Q --> U[Upload]
```

- **Trend** — finds angles worth covering from YouTube trends (real API when `YOUTUBE_API_KEY` is set)
- **Planner** — decides what to research, and where, before any search runs
- **Research** — multi-round web/YouTube research with an evidence pipeline; only cross-source-verified claims reach the script
- **Competitor** — scans existing coverage so the video differentiates
- **Script** — drafts hook, sections, and CTA
- **SEO** — title, description, tags, keywords, category
- **Voice / Video / Thumbnail** — narration lines, scene plan, and thumbnail design
- **Quality** — scores the package; a failed gate (`approved: false`) blocks upload
- **Upload** — final publish package (title, description, schedule, visibility)

Run three ways: **mock** (deterministic sample output, no keys — works out of the box), **real** (`GEMINI_API_KEY` switches every agent to Gemini), or **hybrid** (mock pipeline with live YouTube/web-search tools feeding the trend, research, and competitor agents).

## Features

| | |
| --- | --- |
| ⚙️ **Durable pipeline** | ARQ job queue (Redis), resumable runs, per-agent timeouts, circuit breaker, idempotency keys, safe cancel — a failed run resumes from the failed agent |
| 🔐 **Auth & rate limits** | SHA-256-hashed API keys (`X-API-Key`), per-key rate limits, bootstrap key support |
| 💰 **Cost control** | Per-run token/cost rollups, hard spend ceiling (`COST_BUDGET_USD`), Redis result cache that dedupes identical agent inputs at zero token cost |
| 📡 **Live streaming** | WebSocket → SSE → polling fallback chain; terminal runs replay persisted events on load |
| 🖥️ **Ops-ready** | JSON structured logs with request/run correlation, OpenTelemetry traces (OTLP), Prometheus metrics + Grafana dashboards, Sentry error tracking |
| 🔁 **Operational API** | Rerun (restart from agent 1), retry (resume from the failed agent), cancel, soft-delete, pagination |
| 🧪 **Tested** | 112 backend tests (pytest), frontend unit tests (Vitest), full CI in GitHub Actions |

## Tech stack

**Backend** — Python 3.12 · FastAPI · SQLAlchemy 2 · PostgreSQL 16 · Redis · ARQ · Gemini (`google-genai`) · Alembic · OpenTelemetry · Prometheus · Sentry

**Frontend** — Next.js 16 · React 19 · TypeScript · Tailwind CSS v4 · shadcn/ui · React Flow (@xyflow/react 12) · TanStack Query 5

**Infra** — Docker Compose (postgres, redis, backend, worker, optional prometheus + grafana)

## Quick start

Requires Docker + Docker Compose and Node.js ≥ 20.

```bash
# 1. Configure (everything optional — mock mode needs no keys)
cp .env.example .env

# 2. Boot the backend + database + queue worker
docker compose up -d --build

# 3. Run the frontend
cd frontend
npm install
npm run dev
```

Open **http://localhost:3000** → create a project → **Generate**. The board animates through all eleven agents; outputs appear below it. API docs live at **http://localhost:8000/docs**.

```bash
curl http://localhost:8000/health   # -> {"status":"ok", ...}
```

### Going live

Add keys to `.env` (see [`.env.example`](.env.example) for every option):

| Variable | Purpose |
| --- | --- |
| `GEMINI_API_KEY` | Real AI agents (mock otherwise) |
| `YOUTUBE_API_KEY` | YouTube search/trending data for trend, research, competitor |
| `WEB_SEARCH_PROVIDER` + `WEB_SEARCH_API_KEY` | `tavily` or `serpapi` web search |
| `BOOTSTRAP_API_KEY` | Pre-create an API key at startup (or use the Settings page) |

## Repository layout

```
creatoros/
├── backend/              FastAPI API, 11 agents, orchestrator, ARQ worker
│   ├── app/pipeline/     agents, prompts, LLM client, tools, cache
│   ├── migrations/       Alembic migrations
│   ├── tests/            pytest suite
│   └── eval/             research-quality evaluation harness
├── frontend/             Next.js dashboard, pipeline board, settings
├── shared/               JSON Schema contracts (agent I/O, run events)
├── docker/               Container images
├── docs/                 Architecture, agent contracts, ADRs, MVP roadmap
└── docker-compose.yml    Postgres + Redis + backend + worker (+ ops profile)
```

## Development

```bash
# backend (from backend/)
pip install -e ".[dev]"
ruff check .
pytest -q
alembic upgrade head && alembic check

# frontend (from frontend/)
npm run lint
npx tsc --noEmit
npm test
npm run build
```

CI runs all of the above on every push/PR ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)).

## Roadmap

Shipped: **V1** (skeleton + mock pipeline) → **Phases 2–4** (durable queue, auth, rate limiting, caching, budgets, real tools, WebSocket board, observability).

In progress (**V3**, see [`docs/MVP.md`](docs/MVP.md)): ElevenLabs TTS + Pexels footage + FFmpeg rendering, thumbnail generation, YouTube upload with OAuth2 draft-first review, human-in-the-loop review UI, analytics feedback loop, production deployment.

## Documentation

- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — system design
- [`docs/AGENTS.md`](docs/AGENTS.md) — per-agent contracts
- [`docs/SETUP.md`](docs/SETUP.md) — detailed setup & troubleshooting
- [`docs/adr/`](docs/adr/) — architecture decision records
- [`CHANGELOG.md`](CHANGELOG.md) — release history

---

> Working name. Project structure and API are evolving as V3 lands.
