# MVP scope & roadmap

## V1 — Skeleton

Goal: a runnable end-to-end demo of the pipeline with zero external dependencies.

- [x] Repo scaffold (README, env template, gitignore)
- [x] Shared JSON Schema contracts (`shared/`)
- [x] Backend: FastAPI, Postgres models (Project, Run, AgentResult), REST API, SSE stream
- [x] Orchestrator running the pipeline in **mock mode** (deterministic, instant)
- [x] Gemini key-gated real mode for every agent (structured JSON output)
- [x] Frontend: dashboard, new-project form, project page with React Flow pipeline board
- [x] Docker Compose: postgres + redis + backend
- [ ] Auth (deferred — no accounts in V1, single anonymous user)

## V2 — Real pipeline

- [x] Async job queue (ARQ + Redis; `REDIS_URL` reserved in env) — Phase 2
- [x] Orchestrator as a state machine: per-agent retries, timeouts, checkpoints, resume-from-failed-step — Phase 2
- [x] Real trend/research/competitor tools (YouTube + web search APIs) with source citations — Phase 4
- [x] Result caching in Redis (dedupe expensive research calls, cut token costs) — Phase 4
- [x] Quality agent: checklist-based self-review + content-policy gate (approved=false blocks upload) — Phase 3
- [x] Evidence-driven research: planner agent, verified claims, multi-dimension quality gate, eval harness — Phase 4
- [x] Cost & token budget per agent, cost dashboard — Phase 4
- [x] Auth: hashed API keys, bootstrap, key management UI — Phase 3 (accounts/OAuth in V3)
- [x] Rate limiting (slowapi, keyed on key/IP) — Phase 3
- [x] Pagination + soft-delete on projects/runs — Phase 3
- [x] WebSocket upgrade for the live board (SSE kept as fallback) — Phase 4
- [x] Observability: structured logs, request/run tracing — Phase 4

## V3 — Media artifacts & production creator platform

- [x] Rendering stack: ElevenLabs → edge-tts → synthetic TTS chain, Pexels stock footage, FFmpeg/MoviePy assembly with burned-in captions
- [x] Thumbnail generation (frame sampling + scoring + title compositing)
- [x] Per-run media artifacts & manifest — honest bill of materials (providers, mode, cost) served to the UI
- [x] Frontend redesign — emerald palette, Inter/JetBrains Mono, responsive desktop + mobile layouts
- [ ] YouTube Data API v3 upload with OAuth2, quota-aware scheduling, draft-first review
- [ ] Human-in-the-loop review UI (approve / edit / regenerate per artifact) before publish
- [ ] Analytics feedback loop (views/CTR → trend & thumbnail agents)
- [ ] Secret management, production deploy targets (VPS / cloud)
- [ ] Contract tests between frontend/backend, e2e suite

## Non-goals (for now)

- Multi-tenant SaaS features, billing, teams
- Long-form background research memory across runs
- Non-YouTube platforms (Shorts-first workflow is out of scope)