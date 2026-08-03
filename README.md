# CreatorOS

An AI-powered multi-agent platform that researches, writes, plans, edits, and
publishes YouTube content with minimal human intervention.

> Working name. Current status: **skeleton** — full repository scaffold with
> stubbed agents and mock-mode demo data. No real AI prompts, rendering, or
> YouTube upload yet.

## How it works

The user answers a few questions (niche, length, style, audience, language,
upload time) and presses **Generate**. Ten specialized agents then run the
pipeline:

```
Trend → Research → Competitor → Script → SEO → Voice → Video → Thumbnail → Quality → Upload
```

Each agent is a small, focused module with a typed contract (see
[`docs/AGENTS.md`](docs/AGENTS.md)) instead of one giant prompt.

## Repository layout

```
creatoros/
├── frontend/    Next.js + TypeScript + Tailwind + shadcn/ui + React Flow dashboard
├── backend/     Python 3.12 FastAPI — agents, orchestrator, API, workers
├── shared/      Cross-language contracts (JSON Schema) shared by both sides
├── docker/      Container images (backend, future frontend)
├── docs/        Architecture, agent contracts, MVP scope, setup guide
└── docker-compose.yml   Postgres + Redis + backend
```

## Quickstart

Requires: Docker + Docker Compose, Node.js ≥ 20.

```bash
# 1. Copy env (everything optional — skeleton runs mocked without keys)
cp .env.example .env

# 2. Start Postgres, Redis and the backend
docker compose up -d postgres redis
docker compose build backend
docker compose up -d backend

# 3. Start the dashboard
cd frontend
npm install
npm run dev
```

Open http://localhost:3000 → create a project → **Generate** → watch the
10-agent pipeline light up (mocked, instant). Add `GEMINI_API_KEY` to `.env`
and restart the backend to switch agents to real Gemini calls.

Full details: [`docs/SETUP.md`](docs/SETUP.md).

## Docs

- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — system design & tech stack
- [`docs/AGENTS.md`](docs/AGENTS.md) — agent contracts (inputs, outputs, tools)
- [`docs/MVP.md`](docs/MVP.md) — version 1/2/3 scope and roadmap
- [`docs/SETUP.md`](docs/SETUP.md) — local development guide
- [`shared/`](shared/) — JSON Schema contracts between frontend and backend
