<div align="center">

# CreatorOS

**Autonomous 14-Agent Studio for Video Research, Scripting, Rendering, and Publishing**

An enterprise-grade, end-to-end autonomous content creation engine. From six seed inputs to a fully produced, narrated, and rendered 1080p MP4 video uploaded to YouTube with burned-in captions, custom thumbnails, and verifiable source claims.

[![CI](https://github.com/Omganesh014/CreatorsOS/actions/workflows/ci.yml/badge.svg)](https://github.com/Omganesh014/CreatorsOS/actions/workflows/ci.yml)
[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Next.js 16](https://img.shields.io/badge/Next.js-16-black?logo=next.js&logoColor=white)](https://nextjs.org/)
[![React 19](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black)](https://react.dev/)
[![TypeScript](https://img.shields.io/badge/TypeScript-5.0+-3178C6?logo=typescript&logoColor=white)](https://www.typescriptlang.org/)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)
[![Tests](https://img.shields.io/badge/Tests-236%20Passing-brightgreen)](https://github.com/Omganesh014/CreatorsOS)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

<br />

<img src="redesign-desktop.png" alt="CreatorOS Desktop Dashboard" width="880" />

</div>

---

## Table of Contents

- [Overview](#overview)
- [The 14-Agent Pipeline](#the-14-agent-pipeline)
- [Core Architecture & Capabilities](#core-architecture--capabilities)
- [Tech Stack](#tech-stack)
- [Quick Start](#quick-start)
  - [1. One-Click Boot (Docker Compose)](#1-one-click-boot-docker-compose)
  - [2. Local Development](#2-local-development)
  - [3. Zero-Config Mock Mode](#3-zero-config-mock-mode)
- [Configuration & Providers](#configuration--providers)
- [Media Artifacts & Run Manifest](#media-artifacts--run-manifest)
- [Repository Structure](#repository-structure)
- [Verification & Testing](#verification--testing)
- [Roadmap & Contributing](#roadmap--contributing)
- [License](#license)

---

## Overview

CreatorOS transforms high-level creator prompts into fully finished YouTube videos. Instead of waiting on black-box spinners, users monitor an interactive **React Flow canvas** streaming live agent execution in real time via WebSockets.

### What the Pipeline Produces
- 🎯 **Differentiated Angles**: Real-time competitor and YouTube trend analysis.
- 🔬 **Evidence-Backed Scripts**: Multi-step web research where only cross-verified claims enter the script.
- 🎙️ **Studio-Grade Narration**: ElevenLabs audio with Edge-TTS and synthetic offline fallbacks.
- 🧑‍💼 **AI Presenter Video**: Optional lip-synced talking-head avatar (D-ID / HeyGen) reading narration.
- 🎬 **Rendered MP4**: FFmpeg composition with stock footage, audio tracks, and burned-in captions.
- 🖼️ **Frame-Picked Thumbnail**: Intelligent video frame scoring composited with headline typography.
- 🛡️ **Automated Quality Gate**: Comprehensive review ensuring content safety and audio-visual sync.
- ▶️ **Idempotent YouTube Publishing**: Resumable Google Data API v3 upload into private draft status.
- 🧾 **Honest Run Manifest**: Verifiable bill of materials listing exact providers, token counts, and costs.

---

## The 14-Agent Pipeline

Every stage is encapsulated in a dedicated agent governed by typed JSON Schema contracts defined in [`shared/agent-io.schema.json`](shared/agent-io.schema.json). If an agent fails contract validation, the pipeline stops and alerts the operator.

```mermaid
flowchart TD
    subgraph P1["Phase 1: Intelligence & Strategy"]
        T["1. Trend Agent\n(YouTube Data API / Serper)"] --> PL["2. Planner Agent\n(Research Strategy)"]
        PL --> R["3. Research Agent\n(Multi-round Claim Verification)"]
        R --> C["4. Competitor Agent\n(Differentiation Analysis)"]
    end

    subgraph P2["Phase 2: Narrative & Creative"]
        C --> S["5. Script Agent\n(Hook, Beats, CTA)"]
        S --> SEO["6. SEO Agent\n(Metadata, Tags, Keywords)"]
        SEO --> V["7. Voice Agent\n(Cadence & Delivery)"]
        V --> V2["8. Video Agent\n(Scene Breakdown & B-Roll)"]
    end

    subgraph P3["Phase 3: Media Assembly"]
        V2 --> TTS["9. TTS Agent\n(ElevenLabs / Edge-TTS)"]
        TTS --> F["10. Footage Agent\n(Pexels Stock / AI Avatar)"]
        F --> RD["11. Render Agent\n(FFmpeg MP4 & Subtitles)"]
        RD --> TH["12. Thumbnail Agent\n(Frame Extraction & Composite)"]
    end

    subgraph P4["Phase 4: Governance & Distribution"]
        TH --> Q["13. Quality Gate\n(Policy & Integrity Checks)"]
        Q -->|Approved| U["14. Upload Agent\n(YouTube Resumable API)"]
        Q -.->|Blocked| H["Halt Pipeline\n(Detailed Diagnostics UI)"]
    end

    style P1 fill:#0f172a,stroke:#38bdf8,stroke-width:1px,color:#fff
    style P2 fill:#0f172a,stroke:#818cf8,stroke-width:1px,color:#fff
    style P3 fill:#0f172a,stroke:#34d399,stroke-width:1px,color:#fff
    style P4 fill:#0f172a,stroke:#f43f5e,stroke-width:1px,color:#fff
```

### Agent Responsibilities

| Agent | Contract Role | Primary Provider | Fallback Mode |
|---|---|---|---|
| **Trend** | Detects high-velocity topics and angles | YouTube Data API v3 | Static curated trends |
| **Planner** | Deconstructs the topic into search queries | Multi-provider LLM | Deterministic query plan |
| **Research** | Extracts verified facts with URLs | Tavily / SerpAPI | Heuristic synthesis |
| **Competitor** | Identifies saturated angles to avoid | YouTube Search | Heuristic differentiation |
| **Script** | Drafts structured narration lines and visual cues | Gemini 2.5 Pro / GPT-4o | Tiered local prompt templates |
| **SEO** | Generates titles, tags, descriptions, category | Multi-provider LLM | Rule-based metadata generator |
| **Voice** | Formats narration cadence and speaker tone | Multi-provider LLM | Standard neutral narrator |
| **Video** | Generates timed scene breakdown and b-roll hints | Multi-provider LLM | Proportional time budgeter |
| **TTS** | Synthesizes high-fidelity voice tracks per scene | ElevenLabs | Edge-TTS ➔ Synthetic tone generator |
| **Footage** | Fetches video b-roll or lip-synced talking head | Pexels / D-ID / HeyGen | Algorithmic procedural stills |
| **Render** | Composites audio, video, and burns captions | FFmpeg 6.0+ | Direct software stream encoder |
| **Thumbnail** | Computes aesthetic score per frame and overlays copy | Pillow + FFmpeg | Procedural gradient card |
| **Quality** | Enforces content safety, policy, and AV consistency | Multi-provider LLM | Strict schema rule engine |
| **Upload** | Publishes private draft to channel with idempotency key | YouTube Data API v3 | Local artifact storage |

---

## Core Architecture & Capabilities

```
                  ┌─────────────────────────────────────────────────────────┐
                  │                 Next.js 16 App Router                   │
                  │   (React 19 · React Flow Canvas · Tailwind CSS v4)      │
                  └────────────▲───────────────────────────────┬────────────┘
                               │                               │
                      WebSocket / SSE                   HTTP REST Calls
                   (Live Event Streaming)           (Session Cookie / API Key)
                               │                               │
                  ┌────────────┴───────────────────────────────▼────────────┐
                  │                    FastAPI Backend                      │
                  │   (Auth Scoping · Rate Limiting · Validation · Routes)  │
                  └────────────┬───────────────────────────────┬────────────┘
                               │                               │
                         PostgreSQL 16                     Redis 7
                      (Alembic Migrations)          (ARQ Queue & PubSub)
                               │                               │
                               │                        ┌──────▼────────────┐
                               │                        │  ARQ Job Worker   │
                               └────────────────────────┤  (14-Agent Flow)  │
                                                        └──────┬────────────┘
                                                               │
                                               ┌───────────────┴───────────────┐
                                               ▼                               ▼
                                    Third-Party Providers              Media Artifacts
                                (Gemini · ElevenLabs · YouTube)       (MP4 · SRT · PNG)
```

### 1. Multi-Provider LLM Engine
Switch seamlessly between providers using `LLM_PROVIDER=auto|gemini|openai|groq`. When set to `auto`, CreatorOS dynamically selects the optimal model based on available environment credentials:
- **Google Gemini**: `gemini-2.5-flash` (fast tasks) and `gemini-2.5-pro` (synthesis & research).
- **OpenAI**: `gpt-4o`.
- **Groq**: Ultra-low-latency inference via `llama-3.3-70b-versatile`.

### 2. Robust Ownership & Security Architecture
- **Dual Authentication**: Session-based browser authentication with Google OAuth 2.0 (`AUTH_MODE=oauth`) combined with cryptographic SHA-256 API keys (`X-API-Key`) for CLI/headless operations.
- **Strict Row-Level Scoping**: Users only access their own projects and runs. Operator API keys can manage global runs.
- **Rate Limiting**: Distributed Redis token-bucket limiter with process-local memory fallback (`slowapi`).
- **Protected Media Endpoint**: Signed media tokens ensure generated videos and thumbnails are never world-readable.

### 3. Fault-Tolerant Background Orchestration
- **ARQ Job Queue**: Jobs survive API restarts, execute asynchronously, and support safe cancellations.
- **Stage-Aware Retries**: An interrupted or failed run resumes directly from the failed agent without re-executing upstream work.
- **Content-Addressed Idempotency**: Video uploads use SHA-256 content hashes to guarantee YouTube publish actions are never duplicated even across worker crashes or retries.
- **Redis Result Cache**: Identical agent tasks are cached by prompt hash and configuration, saving API tokens and execution time.

### 4. Enterprise Observability
- **OpenTelemetry Tracing**: Distributed spans covering every agent stage with OTLP/HTTP collector export.
- **Prometheus Metrics**: Scrape-ready `/metrics` endpoint with optional bearer token authorization.
- **Structured JSON Logging**: Every log entry includes correlated `request_id`, `run_id`, and `agent` lineage.

---

## Tech Stack

| Layer | Technologies |
|---|---|
| **Backend API** | Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic |
| **Worker & Queue** | ARQ, Redis 7, AsyncIO |
| **Media & Audio** | FFmpeg, Pillow, Edge-TTS, ElevenLabs |
| **AI & LLM** | Google GenAI SDK, OpenAI SDK, Groq SDK |
| **Frontend** | Next.js 16 (App Router), React 19, TypeScript, Tailwind CSS v4 |
| **UI Components** | Radix UI, shadcn/ui, Lucide Icons, @xyflow/react (React Flow 12) |
| **Data Fetching** | TanStack Query 5 (React Query), Native Server Components |
| **Observability** | OpenTelemetry, Prometheus Client, Sentry SDK |
| **DevOps** | Docker, Docker Compose, GitHub Actions CI |

---

## Quick Start

### 1. One-Click Boot (Docker Compose)

The fastest way to spin up the entire production environment (PostgreSQL, Redis, API, Worker):

```bash
# 1. Clone repository
git clone https://github.com/Omganesh014/CreatorsOS.git
cd CreatorsOS

# 2. Configure environment (works out of the box with defaults)
cp .env.example .env

# 3. Start containers
docker compose up -d --build
```

- **Web Dashboard**: [http://localhost:3000](http://localhost:3000)
- **FastAPI Interactive Docs**: [http://localhost:8000/docs](http://localhost:8000/docs)
- **API Health Check**: `curl http://localhost:8000/health`

---

### 2. Local Development

#### Backend Setup

```bash
cd backend
python -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate

# Install dependencies
pip install -e ".[dev]"

# Run database migrations
alembic upgrade head

# Start FastAPI API server
uvicorn app.main:app --reload --port 8000

# Start ARQ background worker (in a separate terminal)
python -m arq worker.WorkerSettings
```

#### Frontend Setup

```bash
cd frontend

# Install Node dependencies
npm install

# Start Next.js development server
npm run dev
```

Visit [http://localhost:3000](http://localhost:3000) to begin creating projects.

---

### 3. Zero-Config Mock Mode

Don't have API keys yet? Set `MOCK_MODE=true` in your `.env` (or leave provider keys empty). CreatorOS will run fully deterministically:
- Agents simulate natural generation delay.
- Narration falls back to Edge-TTS or synthetic tones.
- Footage generates crisp scene gradients and title cards.
- Full MP4 video assembly runs locally via FFmpeg with zero cost.

---

## Configuration & Providers

Configure your `.env` to enable real-world providers. See [`.env.example`](.env.example) for a full template.

```ini
# ==========================================
# AI Provider (Gemini / OpenAI / Groq)
# ==========================================
LLM_PROVIDER=auto
GEMINI_API_KEY=your_gemini_api_key
OPENAI_API_KEY=your_openai_api_key
GROQ_API_KEY=your_groq_api_key

# ==========================================
# Audio & Video Production
# ==========================================
ELEVENLABS_API_KEY=your_elevenlabs_key
PEXELS_API_KEY=your_pexels_key
AVATAR_ENABLED=false
D_ID_API_KEY=your_did_api_key

# ==========================================
# Research & Web Intelligence
# ==========================================
YOUTUBE_API_KEY=your_youtube_data_api_key
WEB_SEARCH_PROVIDER=tavily  # tavily | serpapi | none
WEB_SEARCH_API_KEY=your_search_api_key

# ==========================================
# Direct YouTube Publishing
# ==========================================
YOUTUBE_UPLOAD_ENABLED=true
YOUTUBE_CLIENT_ID=your_oauth_client_id
YOUTUBE_CLIENT_SECRET=your_oauth_client_secret
YOUTUBE_REFRESH_TOKEN=your_oauth_refresh_token

# ==========================================
# Security & Access Control
# ==========================================
AUTH_MODE=dev              # 'dev' for login-free dev; 'oauth' for Google sign-in
BOOTSTRAP_API_KEY=cos_secretkey123
RATE_LIMIT_ENABLED=true
COST_BUDGET_USD=2.00
```

> [!TIP]
> The **Settings** page in the web UI includes a live **Readiness Panel** that automatically checks and displays which provider credentials are functional without exposing raw secrets.

---

## Media Artifacts & Run Manifest

Every run isolates its outputs in a deterministic folder hierarchy under `media/runs/<run_id>/`:

```
media/runs/b49c6a23-6e34-40b6-8a7e-1b1f6825a523/
├── manifest.json              # Machine-readable bill of materials
├── tts/
│   ├── line_00.wav            # Scene 1 narration
│   └── line_01.wav            # Scene 2 narration
├── footage/
│   ├── clip_00.mp4            # Scene 1 b-roll clip
│   └── clip_01.mp4            # Scene 2 b-roll clip
├── render/
│   ├── video.mp4              # Final composite 1080p MP4
│   └── captions.srt           # Timestamped burned subtitle track
└── thumbnail/
    └── thumbnail.png          # High-contrast 1280x720 cover image
```

### The Run Manifest (`manifest.json`)
The manifest ensures transparent and verifiable execution:

```json
{
  "schema_version": 1,
  "run_id": "b49c6a23-6e34-40b6-8a7e-1b1f6825a523",
  "mode": "free",
  "providers": {
    "llm": "gemini-2.5-flash",
    "tts": "edge-tts",
    "footage": "generated",
    "render": "ffmpeg"
  },
  "metrics": {
    "total_input_tokens": 1420,
    "total_output_tokens": 890,
    "total_cost_usd": 0.0034,
    "duration_s": 42.6
  }
}
```

---

## Repository Structure

```
CreatorsOS/
├── backend/
│   ├── app/
│   │   ├── api/             # FastAPI REST & WebSocket routers
│   │   ├── pipeline/        # 14-agent definitions, prompts, orchestrator
│   │   │   ├── agents/      # Agent implementations (trend, script, render, etc.)
│   │   │   ├── llm.py       # Multi-provider LLM adapter (Gemini, OpenAI, Groq)
│   │   │   └── rendering.py # FFmpeg composition & subtitle burning
│   │   ├── auth.py          # OAuth2 sessions, principal resolution, scoping
│   │   ├── models.py        # SQLAlchemy ORM models (projects, runs, results)
│   │   └── ratelimit.py     # Redis/Memory fallback rate limiting
│   ├── migrations/          # Alembic versioned database migrations
│   ├── tests/               # 208+ pytest test suite with test doubles
│   └── worker.py            # ARQ async task worker
├── frontend/
│   ├── app/                 # Next.js 16 App Router pages
│   ├── components/          # React Flow board, video player, result cards
│   ├── lib/                 # Type-safe API client and React Query hooks
│   └── public/              # Static assets & brand media
├── shared/
│   └── agent-io.schema.json # Universal JSON Schema contracts
├── deploy/
│   └── prometheus/          # Prometheus configuration & scrape targets
└── docker-compose.yml       # Production container orchestration
```

---

## Verification & Testing

Every commit and pull request must pass exhaustive verification across both environments:

### Backend Test Suite & Static Analysis
```bash
cd backend
# Run full test suite across all 27 modules
pytest -v

# Run fast linter & code style checks
ruff check .

# Validate Alembic database migrations
alembic check
```

### Frontend Type Safety & Component Tests
```bash
cd frontend
# Run Vitest test suites
npm test

# Verify 100% strict TypeScript compliance
npx tsc --noEmit

# Verify Next.js production build
npm run build
```

---

## Roadmap & Contributing

- [x] **V1 — Autonomous Core**: 14-agent contracts, orchestrator, deterministic mock pipeline.
- [x] **V2 — Queue & Streaming**: ARQ background worker, WebSocket live canvas, SSE fallback.
- [x] **V3 — Media Production**: Edge-TTS / ElevenLabs integration, FFmpeg MP4 composition, thumbnail scoring.
- [x] **V4 — Enterprise Security**: Multi-provider LLMs, Google OAuth sign-in, session management, Alembic migrations.
- [x] **V5 — YouTube Publishing**: Resumable Data API v3 publishing, idempotent upload recovery, talking-head avatars.
- [ ] **Next — Direct Channel Integration**: In-app YouTube OAuth consent flow & direct token management.
- [ ] **Next — Object Storage Externalization**: Native S3 / Cloudflare R2 media upload support.

Contributions are welcome! Please feel free to submit a pull request or open an issue for feature discussions.

---

## License

Distributed under the MIT License. See [`LICENSE`](LICENSE) for more information.
