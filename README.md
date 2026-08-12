
# CreatorOS

An AI-powered platform that researches, writes, plans, edits, and publishes YouTube
content with minimal human intervention. The user answers a few questions, presses
**Generate**, and a pipeline of ten specialized agents produces a ready-to-publish
video package.

> Working name. **Status: V1 + Phases 2–4 shipped** — auth, rate limiting,
> durable job queue, observability, caching, budgets, real research tools, and a
> live WebSocket board are all implemented and verified in tests. Remaining work is
> V3 production scope (rendering, upload, review UI, deployment) — see **Remaining** below.

## Progress at a glance

| Phase | Scope | Status |
| --- | --- | --- |
| **V1** | FastAPI skeleton, 10-agent mock pipeline, frontend, Docker, contracts | ✅ shipped |
| **V2–1** | Durable ARQ job queue + orchestrator state machine | ✅ shipped |
| **V2–2** | Result caching, real tools, cost budgets, WebSocket, observability | ✅ shipped |
| **Phase 3** | Auth (API keys), rate limiting, pagination, soft-delete, content-policy | ✅ shipped |
| **Phase 4** | Observability, Redis cache, budgets/stats, WS board, external tools, UX refactor | ✅ shipped |
| **V3** | Rendering, thumbnails, YouTube upload, review UI, analytics loop, deploy | ⏳ remaining |

---

## What's done

### Backend (`backend/`)
- **FastAPI** service (Python 3.12), SQLAlchemy 2.x, Postgres 16 models.
- **10-agent pipeline** run by an orchestrator in strict order, every output
  validated against its Pydantic contract before passing downstream:
  `trend → research → competitor → script → seo → voice → video → thumbnail → quality → upload`.
- **Mock mode** by default: every agent returns deterministic sample output (no
  network, no keys). Setting `GEMINI_API_KEY` switches all agents to real Gemini
  calls with structured-JSON output.

#### Phase 2 — durable pipeline
- **ARQ job queue** (`worker.py`, compose service `worker`); the API falls back to
  in-process execution when Redis is down.
- **Orchestrator state machine**: idempotent/resumable runs — completed agents are
  skipped, failed runs resume from the failed agent, per-agent `AGENT_TIMEOUT_S`,
  circuit breaker, idempotency keys, and safe cancellation. Migration `0003`.
- `rerun`, `retry-agent`, and `cancel` endpoints for operational control.

#### Phase 3 — security & data
- **API-key auth (ADR-0002)**: hashed SHA-256 keys, bootstrap rule + `BOOTSTRAP_API_KEY`,
  `X-API-Key` required on all mutations (GET/SSE stay open). Migration `0004`.
- **Rate limiting** (`slowapi`): keyed on API key → client IP; run creation,
  generic mutations, and key creation each get a limit.
- **Pagination** (`{items, total, limit, offset}`) + **soft-delete** on projects.
- **Content-policy gate**: quality `approved: false` fails the `upload` agent and
  ends the run — a hard guard against publishing unapproved content.

#### Phase 4 — production hardening & real tools
- **Observability**: JSON structured logs, `RequestContextMiddleware` issuing
  `X-Request-ID`, and `request_id`/`run_id` contextvars correlating API + worker logs.
- **Redis result cache**: content-addressed agent outputs (`agent + config + input
  window` digest) — cache hits reuse a prior LLM result at zero token cost; input
  changes automatically miss, so no invalidation is needed.
- **Cost & token budgets**: per-run token/cost rollups on `GET /runs/{id}` and a
  `GET /projects/{id}/stats` endpoint; runs stop with `cost budget exceeded` past
  `COST_BUDGET_USD`.
- **WebSocket transport**: `GET /runs/{id}/ws` replays persisted events and streams
  live ones (Redis pub/sub → DB poll fallback), closing cleanly on terminal runs.
- **Real external tools**: `youtube_search`/`youtube_trending` (YouTube Data API v3)
  and `web_search` (Tavily / SerpApi) feed "ground truth from tools" into the trend,
  research, and competitor prompts via `gather_tools()` — best-effort when keys are
  absent.

### Frontend (`frontend/`)
- **Next.js 16** (App Router, TypeScript, Tailwind v4) + **shadcn/ui** (Radix)
  + **React Flow** (@xyflow/react 12) + **React Query** (@tanstack/react-query 5).
- **Dashboard** (`/`) — project cards, empty state, backend-unreachable notice.
- **New-project form** (`/new`) — the six questions mirroring the JSON Schema,
  validated against the backend schema.
- **Project page** (`/projects/[id]`) — React Query–driven:
  - stats row (runs / completed / failed / spend / budget / tokens),
  - live **pipeline board** over **WebSocket** with SSE + 2s-poll fallback,
    terminal runs replay persisted events on load,
  - per-agent JSON outputs below the board,
  - **run history** table with Rerun / Retry-failed-agent / Cancel,
  - **soft-delete** project with confirm.
- **Settings** (`/settings`) — create, copy, reveal, and revoke API keys; browser
  key stored in `localStorage` and sent as `X-API-Key`.

### Docker infrastructure
- **`docker-compose.yml`** — `postgres:16-alpine` + `redis:7-alpine` + backend
  (+ worker for the durable queue), healthchecked and dependent-start ordered.
- **`docker/backend.Dockerfile`** — `python:3.12-slim`, non-editable install,
  `/health` healthcheck, uvicorn on `0.0.0.0:8000`.

### Shared contracts & docs
- **`shared/`** — machine-readable JSON Schemas both sides validate against.
- **`docs/`** — `ARCHITECTURE.md`, `AGENTS.md` (contracts), `MVP.md` (scope &
  roadmap), `SETUP.md`, `adr/` (e.g. ADR-0002 API keys).

---

## Verification status (current)

- Backend: **`pytest -q` → 112 passed**; `ruff check app tests eval` clean.
- Evaluation harness: `python -m eval.evaluate` runs the pipeline over
  `backend/eval/dataset.jsonl` and reports research verification quality +
  production-gate scores per topic (see `backend/eval/README.md`).
- Migrations: `alembic upgrade head` + `alembic check` clean on a fresh DB.
- Worker imports and starts with logging configured.
- Frontend: `npm run lint`, `npx tsc --noEmit`, `npm test` (15), and
  `npm run build` all clean.
- `docker compose config` valid; `requirements.lock.txt` regenerated.
- ⏳ Live stack smoke-test (containerized, browser E2E post-Phase-4) is **pending** —
  the Docker daemon was unavailable during Phase 4, so new work was verified with
  the API test suite and frontend builds rather than a booted Compose stack.

## Remaining work

### Short-term (verify the live stack)
- Boot `docker compose up -d --build` and re-run the live E2E (create project →
  generate → WebSocket board → stats) against the containerized backend.
- Manual WS-versus-SSE fallback check in dev with Redis running.

### V3 — production creator platform (`docs/MVP.md`)
- **Rendering stack**: ElevenLabs TTS, Pexels stock footage, FFmpeg/MoviePy assembly.
- **Thumbnail generation** (image model + compositing).
- **YouTube Data API v3 upload** with OAuth2, quota-aware scheduling, draft-first review.
- **Human-in-the-loop review UI** (approve / edit / regenerate per artifact) before publish.
- **Analytics feedback loop** (views/CTR → trend & thumbnail agents).
- **Secret management & deploy targets** (VPS / cloud), containerized frontend image.
- **Contract tests** between frontend/backend and an e2e suite.

### V3-adjacent hardening
- Real providers' error handling beyond best-effort (quota, retries, caching of tool hits).
- Full audit trail / per-run tracing spans in logs.

## Run it

Requires Docker + Docker Compose, Node.js ≥ 20.

```bash
cp .env.example .env        # everything optional — mock mode needs no keys
docker compose up -d --build
curl http://localhost:8000/health

cd frontend
npm install
npm run dev                 # open http://localhost:3000
```

- API docs: http://localhost:8000/docs
- Add `GEMINI_API_KEY` (and optionally `YOUTUBE_API_KEY`, `WEB_SEARCH_PROVIDER` +
  `WEB_SEARCH_API_KEY`) to `.env` for real modes. See `.env.example`.
- Stop with `docker compose down`.

Full details: [`docs/SETUP.md`](docs/SETUP.md).

## Repository layout

```
creatoros/
├── backend/              FastAPI — 10 agents, orchestrator, ARQ workers, API
├── frontend/             Next.js 16 + Tailwind + shadcn/ui + React Flow + React Query
├── shared/               JSON Schema contracts shared by frontend and backend
├── docker/               Container images (backend.Dockerfile; frontend later)
├── docs/                 Architecture, agent contracts, MVP roadmap, setup, ADRs
├── docker-compose.yml    Postgres 16 + Redis 7 + backend + worker
└── .dockerignore
```