<div align="center">

# CreatorOS

**An AI-powered content pipeline that researches, writes, renders, and publishes YouTube videos end-to-end.**

Answer six questions, press **Generate**, and a pipeline of fourteen specialized agents produces a publishable video — script, SEO, narration audio, footage (or an AI talking-head presenter), a rendered MP4 with burned-in captions, a thumbnail — then uploads it to YouTube as a private draft for your review.

[![CI](https://github.com/Omganesh014/CreatorsOS/actions/workflows/ci.yml/badge.svg)](https://github.com/Omganesh014/CreatorsOS/actions/workflows/ci.yml)
[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Next.js](https://img.shields.io/badge/Next.js-16-black?logo=next.js&logoColor=white)](https://nextjs.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

---

<img src="redesign-desktop.png" alt="CreatorOS desktop dashboard" width="800" />

</div>

## What it does

A **React Flow** board lights up in real time as each agent runs — streamed over WebSocket (with SSE and polling fallbacks) — so you watch the pipeline work instead of waiting for a spinner. When it finishes you get a complete package:

- 📝 Script + hook, sections, and CTA
- 🔍 SEO title, description, tags, and keywords
- 🎙️ Narrated audio (ElevenLabs → Edge TTS → synthetic fallback)
- 🧑‍💼 Optional AI presenter — a lip-synced talking-head clip (D-ID / HeyGen) that reads your narration
- 🎬 A rendered **MP4** with footage and burned-in captions
- 🖼️ A thumbnail composited from the best frame of the video
- 📦 An honest **run manifest** — what ran, with which providers, at what cost
- ▶️ A real **YouTube upload** (draft-first, idempotent) once the quality gate approves

<p align="center">
  <img src="docs/frontend-project-board.png" alt="Live pipeline board" width="700" />
</p>

## The pipeline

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
    V2 --> TTS[TTS]
    TTS --> F[Footage]
    F --> RD[Render]
    RD --> TH[Thumbnail]
    TH --> Q[Quality]
    Q --> U[Upload]
```

- **Trend** — finds angles worth covering from YouTube trends (real API when `YOUTUBE_API_KEY` is set)
- **Planner** — decides what to research, and where, before any search runs
- **Research** — multi-round web/YouTube research with an evidence pipeline; only cross-source-verified claims reach the script
- **Competitor** — scans existing coverage so the video differentiates
- **Script** — drafts hook, sections, and CTA
- **SEO** — title, description, tags, keywords, category
- **Voice** — narration lines and narrator style
- **Video** — a timed scene plan
- **TTS** — renders narration audio (ElevenLabs → Edge TTS → synthetic tone)
- **Footage** — fetches stock footage or generates scene stills — or, with `AVATAR_ENABLED`, swaps in a lip-synced AI presenter clip (D-ID uses your real narration audio; any failure falls back to stock automatically)
- **Render** — FFmpeg assembly of the final MP4 with burned-in captions
- **Thumbnail** — scores frames from the video and composites the title into the best one
- **Quality** — scores the package; a failed gate (`approved: false`) blocks upload
- **Upload** — resumable YouTube Data API v3 publish (OAuth2 refresh token), draft-first: nothing goes live until you flip it in Studio. Retrying a run never re-uploads the same final MP4 (content-addressed idempotency)

Run three ways: **mock** (deterministic sample output, no keys — works out of the box), **real** (`GEMINI_API_KEY` switches every agent to Gemini), or **hybrid** (mock pipeline with live YouTube/web-search tools feeding the trend, research, and competitor agents).

## Features

| | |
| --- | --- |
| 🎬 **Real media output** | Narrated MP4 with burned-in captions, frame-picked thumbnail, and a run manifest that honestly reports providers and cost (`$0.00 · edge-tts · generated · 1280×720`) |
| 🧑‍💼 **AI presenter** | Optional talking-head avatar (D-ID / HeyGen), lip-synced to the pipeline's narration, with automatic fallback to stock footage on any failure |
| ▶️ **YouTube publishing** | Resumable Data API v3 upload behind the quality gate, draft-first by default (`YOUTUBE_UPLOAD_ENABLED`), crash-safe retries that can never double-upload |
| 🔍 **Real-mode visibility** | Settings-page readiness panel (which provider keys are live — booleans only, never echoes secrets), a per-run "bill of materials" panel, and diagnostics that explain quality-gate blocks instead of just saying "failed" |
| ⚙️ **Durable pipeline** | ARQ job queue (Redis), resumable runs, per-agent timeouts, circuit breaker, idempotency keys, safe cancel — a failed run resumes from the failed agent without re-running completed work |
| 🔐 **Auth & rate limits** | SHA-256-hashed API keys (`X-API-Key`), per-key rate limits, bootstrap key support |
| 💰 **Cost control** | Per-run token/cost rollups, hard spend ceiling (`COST_BUDGET_USD`), Redis result cache that dedupes identical agent inputs at zero token cost |
| 📡 **Live streaming** | WebSocket → SSE → polling fallback chain; terminal runs replay persisted events on load |
| 🖥️ **Ops-ready** | JSON structured logs with request/run correlation, OpenTelemetry traces (OTLP), Prometheus metrics + Grafana dashboards, Sentry error tracking |
| 🔁 **Operational API** | Rerun (restart from agent 1), retry (resume from the failed agent), cancel, soft-delete, pagination |
| 🧪 **Tested** | 136 backend tests (pytest), frontend unit tests (Vitest), full CI in GitHub Actions |

## Tech stack

- **Backend** — Python 3.12 · FastAPI · SQLAlchemy 2 · PostgreSQL 16 · Redis · ARQ · Gemini (`google-genai`) · Alembic · FFmpeg · Pillow · OpenTelemetry · Prometheus · Sentry
- **Frontend** — Next.js 16 · React 19 · TypeScript · Tailwind CSS v4 · shadcn/ui · React Flow (@xyflow/react 12) · TanStack Query 5
- **Infra** — Docker Compose (postgres, redis, backend, worker, optional prometheus + grafana)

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

Open **http://localhost:3000** → create a project → **Generate**. The board animates through all fourteen agents; outputs and the rendered video appear below it. API docs live at **http://localhost:8000/docs**.

```bash
curl http://localhost:8000/health   # -> {"status":"ok", ...}
```

> The backend requires an API key for mutations. Create one on the **Settings** page (bootstrap), set `BOOTSTRAP_API_KEY` to pre-create it at startup, or save an existing key there — the frontend stores it in `localStorage` automatically.

### Going live

Add keys to `.env` (see [`.env.example`](.env.example) for every option, and [`docs/REAL_MODE.md`](docs/REAL_MODE.md) for a step-by-step real-mode + publishing walkthrough):

| Variable | Purpose |
| --- | --- |
| `GEMINI_API_KEY` | Real AI agents — the master real-mode switch (mock otherwise) |
| `ELEVENLABS_API_KEY` | Real TTS narration (Edge TTS / synthetic fallback otherwise) |
| `PEXELS_API_KEY` | Real stock footage (generated stills otherwise) |
| `YOUTUBE_API_KEY` | YouTube search/trending data for trend, research, competitor |
| `WEB_SEARCH_PROVIDER` + `WEB_SEARCH_API_KEY` | `tavily` or `serpapi` web search |
| `YOUTUBE_CLIENT_ID` / `_SECRET` / `_REFRESH_TOKEN` + `YOUTUBE_UPLOAD_ENABLED` | Direct YouTube publishing (one-time OAuth helper in [`backend/scripts/`](backend/scripts/)) |
| `D_ID_API_KEY` or `HEYGEN_API_KEY` + `AVATAR_ENABLED` | AI talking-head presenter (optional) |
| `BOOTSTRAP_API_KEY` | Pre-create an API key at startup (or use the Settings page) |

The **Settings page readiness panel** shows which of these are detected at a glance (booleans only — secrets are never echoed back).

## Media artifacts

Each run writes its artifacts under `MEDIA_DIR` (`media/` by default) and serves them at `/media/...`:

```
media/runs/<run-id>/
├── manifest.json          # providers, mode, video specs, cost
├── tts/line_00.mp3 ...    # per-line narration audio
├── footage/clip_00.mp4    # stock footage or generated stills
├── render/video.mp4       # final MP4 with burned-in captions
├── render/captions.srt    # caption track
└── thumbnail/thumbnail.png  # frame-picked title composite
```

The [run manifest](docs/ARCHITECTURE.md) is the honest bill of materials: it records the mode (`premium` when any paid provider was used, else `free`), the provider per stage, the video specs, and the estimated cost summed from the agent results — so the UI can show exactly what actually ran.

## Repository layout

```
creatoros/
├── backend/              FastAPI API, 14 agents, orchestrator, ARQ worker
│   ├── app/pipeline/     agents, prompts, LLM client, tools, cache, rendering
│   ├── migrations/       Alembic migrations
│   ├── tests/            pytest suite
│   └── eval/             research-quality evaluation harness
├── frontend/             Next.js dashboard, pipeline board, media playback, settings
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

Shipped: **V1** (skeleton + mock pipeline) → **Phases 2–4** (durable queue, auth, rate limiting, caching, budgets, real tools, WebSocket board, observability) → **V3 media artifacts** (TTS chain, footage, FFmpeg rendering, frame-picked thumbnails, run manifest) + frontend redesign → **real mode end-to-end** (LLM injection fix, direct YouTube publishing with idempotency, talking-head avatar, readiness/manifest/diagnostics UI — see [`docs/IMPROVEMENT_PLAN.md`](docs/IMPROVEMENT_PLAN.md)).

Next up (prioritized backlog in [`docs/IMPROVEMENT_PLAN.md`](docs/IMPROVEMENT_PLAN.md)): in-UI YouTube OAuth connect, avatar preview & setup, pre-run cost estimates, a `doctor` preflight command, S3/GCS media externalization, and multi-worker rate limiting.

## Documentation

- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — system design
- [`docs/AGENTS.md`](docs/AGENTS.md) — per-agent contracts
- [`docs/REAL_MODE.md`](docs/REAL_MODE.md) — real-mode, YouTube publishing & avatar setup + smoke test
- [`docs/SETUP.md`](docs/SETUP.md) — detailed setup & troubleshooting
- [`docs/UPLOAD_IDEMPOTENCY.md`](docs/UPLOAD_IDEMPOTENCY.md) — durable YouTube publish state, retries, and recovery
- [`docs/IMPROVEMENT_PLAN.md`](docs/IMPROVEMENT_PLAN.md) — usability assessment & prioritized backlog
- [`docs/MVP.md`](docs/MVP.md) — scope & roadmap
- [`docs/adr/`](docs/adr/) — architecture decision records
- [`CHANGELOG.md`](CHANGELOG.md) — release history

---

> Working name. The API surface is stabilizing; breaking changes are noted in [`CHANGELOG.md`](CHANGELOG.md).

## License

MIT
