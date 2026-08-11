# Architecture

## Overview

CreatorOS is a two-part platform:

- **`frontend/`** — Next.js (App Router, TypeScript, Tailwind, shadcn/ui, React Flow) dashboard. The user answers 6 questions, presses **Generate**, and watches the pipeline run live.
- **`backend/`** — Python 3.12 FastAPI service. Hosts the 10-agent pipeline, the orchestrator, project/run persistence (Postgres), and a live event stream (SSE over Redis pub/sub).

A `shared/` folder holds the cross-language JSON Schema contracts both sides validate against.

## Data flow

```
User → (6 answers) → POST /projects → Project (Postgres)
                         ↓ Generate
                    POST /runs → Run created (status=pending)
                         ↓
              Orchestrator (background task)
                         ↓
    trend → research → competitor → script → seo → voice
    → video → thumbnail → quality → upload
                         ↓
   every status change → event (Redis pub/sub) → SSE → frontend React Flow board
```

## Stack

| Layer | Choice |
| --- | --- |
| API | FastAPI + uvicorn |
| ORM | SQLAlchemy 2.x |
| DB | Postgres 16 (compose service `postgres`) |
| Job queue | ARQ + Redis (see ADR-0001); worker process with retries, dead letters, and health heartbeat. Falls back to in-process execution when Redis is down |
| Events | Redis pub/sub (channels `run:{id}`) consumed by the SSE/WebSocket endpoints, DB-poll fallback |
| AI | `google-genai` SDK; key-gated. Missing `GEMINI_API_KEY` → all agents run in **mock mode** with deterministic sample output |
| Frontend | Next.js (App Router) + Tailwind + shadcn/ui + React Flow + plain `fetch`/EventSource |

## Backend layout

```
backend/
├── app/
│   ├── main.py              # FastAPI app, CORS, router registration
│   ├── config.py            # env-driven settings (pydantic-settings)
│   ├── db.py                # engine + session factory
│   ├── models.py            # Project, Run, AgentResult
│   ├── schemas.py           # Pydantic request/response models
│   ├── api/
│   │   ├── projects.py      # CRUD + Generate (starts a run)
│   │   ├── runs.py          # run detail + agent results
│   │   └── stream.py        # SSE endpoint over Redis pub/sub
│   └── pipeline/
│       ├── orchestrator.py  # sequential executor, event publisher
│       ├── base.py          # Agent ABC + Registry
│       └── agents/
│           ├── trend.py       # 10 agents…
│           ├── research.py
│           ├── competitor.py
│           ├── script.py
│           ├── seo.py
│           ├── voice.py
│           ├── video.py
│           ├── thumbnail.py
│           ├── quality.py
│           └── upload.py
└── tests/
    ├── conftest.py
    └── test_orchestrator.py
```

## Pipeline execution (V1)

1. `POST /projects/{id}/runs` creates a `Run` and spawns a background task.
2. The orchestrator iterates `AGENT_ORDER` (10 names, see `shared/README.md`).
3. Each agent receives `(project_config, prior_outputs)` and returns a dict.
4. Every transition (`agent_started`, `agent_completed`, `agent_failed`, …) is
   persisted (`AgentResult`) **and** published to Redis.
5. The SSE endpoint relays events to the browser, where React Flow colors each node.
6. Runs are instant in mock mode; real mode performs sequential Gemini calls.

## Failure handling (V1)

- An agent exception marks the run `failed` and publishes `run_failed`.
- No retries in V1 — retries/checkpoints/state machine are V2 (see `MVP.md`).

## Frontend layout (key pages)

```
frontend/
├── app/
│   ├── layout.tsx
│   ├── page.tsx               # dashboard: project list + create
│   ├── projects/
│   │   └── [id]/
│   │       └── page.tsx       # detail: Generate + pipeline board
│   └── new/
│       └── page.tsx           # the 6-question form
└── lib/
    ├── api.ts                 # fetch wrapper honoring NEXT_PUBLIC_API_URL
    └── pipeline.ts            # agent metadata (names, colors, layout)
```

## Environment contract

- Backend settings come from `app/config.py` (reads `DATABASE_URL`, `REDIS_URL`, `GEMINI_API_KEY`, `GEMINI_MODEL`).
- Frontend reads `NEXT_PUBLIC_API_URL` (default `http://localhost:8000`).
- `.env.example` documents every variable; missing AI keys mean mock mode, never a crash.
