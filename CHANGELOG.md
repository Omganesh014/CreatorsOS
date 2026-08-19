# Changelog

All notable changes to CreatorOS are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project
adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

Versions apply to the API surface and the `shared/` JSON Schema contracts.
The `shared/` schemas carry their own `version` field (semver) and are
versioned independently: a breaking schema change bumps the major of both
the schema and the API.

## [Unreleased]

### Added
- **Media artifacts stage** — every completed run now ships a playable MP4,
  captions, and a thumbnail, plus an honest bill of materials:
  - **TTS chain** (`tts` agent): ElevenLabs (`ELEVENLABS_API_KEY`) → Microsoft
    Edge TTS (`edge-tts`, free & keyless) → synthetic tone narration (pure
    stdlib, always works). Every line becomes an audio file with probed
    durations.
  - **Footage** (`footage` agent): downloads Pexels stock clips
    (`PEXELS_API_KEY`) or generates gradient scene stills when the key is
    absent — cut to each scene's duration.
  - **Render** (`render` agent): FFmpeg assembly of narration + footage into a
    single MP4 with burned-in captions (`MEDIA_DIR`, `RENDER_WIDTH`,
    `RENDER_HEIGHT`), served at `/media/...`.
  - **Thumbnail** (`thumbnail` agent): samples frames from the rendered video
    at 1/3/5/10/15s, scores each with brightness/contrast/caption-strip
    heuristics, and composites the SEO title into the emptiest quadrant with
    Pillow (`source: video-frame`, with gradient fallback).
  - **Run manifest** (`manifest.py`): providers used per stage, mode
    (`premium`/`free`), video specs, captions/thumbnail URLs, and estimated
    cost — exposed at `GET /runs/{id}/manifest` and rendered on the run card
    (`$0.00 · edge-tts · generated · 1280×720`).
- **Evidence-driven research pipeline** — new `planner` agent decides what to
  research and where before any search runs; `research` now verifies claims
  across multiple sources (cross-domain/trust checks recomputed in Python),
  reports a multi-dimension quality score, and logs degradation entries.
  Eval harness in `backend/eval/` for measuring research quality.
- **Frontend redesign** — emerald palette, Inter/JetBrains Mono type,
  responsive desktop + mobile layouts, and in-view media playback plus
  artifact thumbnails in the project view.
- **Frontend: readable agent results** — each agent's output is now rendered
  as content (script document, narration lines, scene plan, SEO fields with
  copy buttons, thumbnail palette, quality verdict) instead of raw JSON; the
  script can be downloaded as Markdown. Raw JSON stays one toggle away
  (`frontend/components/agent-results.tsx`).
- **Frontend test suite** — Vitest + Testing Library covering the script
  Markdown generator and every agent result view (`npm test`), wired into CI.
- **`app_version` setting** — `Settings.app_version` (default `0.1.0`)
  powers the OTel `service.version` resource attribute, fixing a latent
  `AttributeError` in `setup_otel()` when `OTEL_EXPORTER_OTLP_ENDPOINT` is set.
- **Observability**: JSON structured logs (`LOG_FORMAT`/`LOG_LEVEL`, default
  `json`), a `RequestContextMiddleware` that issues/inherits `X-Request-ID`
  and logs one access line per request, and `request_id`/`run_id` contextvars
  that correlate API and worker logs.
- **Log hygiene**: every log record passes through a redaction filter —
  `cos_…` API keys, `Authorization`/`X-API-Key` header values, and
  `password`/`passwd`/`secret`/`token`/`dsn` values are replaced with
  `[REDACTED]`, and messages longer than 2 KB are truncated.
- **OpenTelemetry tracing** (`app/otel.py`): OTLP/HTTP export fully
  gated on `OTEL_EXPORTER_OTLP_ENDPOINT` — with it unset, tracing is a no-op
  with zero overhead. Spans cover `run_pipeline`, `agent.{name}`,
  `aliquoted` LLM calls, and tool HTTP requests, correlated across worker
  threads by `run_id`/`request_id` attributes. FastAPI auto-instrumentation
  and `OTEL_SERVICE_NAME` (default `creatoros-backend`) included.
- **Prometheus metrics** (`app/metrics.py`): counters/histograms for runs
  (by status), run/agent durations, LLM calls/tokens/cost, tool-call
  outcomes, cache hits, and rate-limit rejections, plus worker gauges
  (  liveness heartbeat, queue depth, dead letters, Redis availability). The
  API exposes `/metrics` on :8000; the worker runs its own metrics server on
  `METRICS_PORT` (default 8001, published on the host as :8001 in compose).
  Added `deploy/prometheus/` (`prometheus.yml`
  + `alerts.yml`: WorkerDown, QueueBacklog, DeadLetterQueue, RunFailureRate,
  CostSpike) and `deploy/grafana/` (provisioned Prometheus datasource +
  CreatorsOS dashboard), brought up via `docker compose --profile ops`.
- **Sentry error tracking**: backend/worker init `sentry-sdk[fastapi]`
  gated on `SENTRY_DSN` with `run_id`/`request_id` tags; frontend initializes
  `@sentry/nextjs` only when `NEXT_PUBLIC_SENTRY_DSN` is set. Both default to
  off.
- **Redis result cache**: content-addressed agent outputs (`agent + config +
  input window` digest) stored in Redis (`RESULT_CACHE_ENABLED`,
  `RESULT_CACHE_TTL`). Cache hits reuse a previous LLM result at zero token
  cost; any upstream input change naturally misses, so no invalidation is
  needed.
- **Tool-result cache**: YouTube search/trending and web-search results are
  content-addressed and deduped in Redis the same way as agent outputs
  (`TOOL_CACHE_TTL`, default 1h), so re-running a trend/research/competitor
  agent with the same query or region skips the external call.
- **Tool resilience**: the external-tool HTTP layer retries transient
  failures (network errors, 5xx, 429) with exponential backoff + jitter,
  honoring `Retry-After`/`backoff` headers; provider quota responses (403/429
  mentioning quota) are detected and skipped without futile retries until the
  window resets. Best-effort contract unchanged — tools still degrade to
  empty results and a logged warning when they finally fail.
- **Worker durability**: pipeline jobs now survive transient infra flaps —
  connection/Redis/SQLAlchemy-operational errors re-enqueue the job with
  backoff (`Retry`, `MAX_TRIES=3` attempts) instead of failing immediately;
  resume is safe thanks to the orchestrator's agent-level checkpoints. Any
  final failure is recorded to a Redis dead-letter list (`arq:deadletter`,
  30d TTL) with run id, attempt, error type/message for post-mortem, and a
  new authenticated `GET /system/worker` endpoint surfaces worker liveness
  (ARQ heartbeat), live queue depth, running/completed/failed/retried counts,
  and dead-letter backlog.
- **Cost & token budgets**: per-run token/cost rollups on `GET /runs/{id}`
  (`total_cost_usd`, `total_input_tokens`, `total_output_tokens`) and a
  `GET /projects/{id}/stats` endpoint (`ProjectStats`: run counts, spend,
  token totals, `COST_BUDGET_USD`). The orchestrator stops a run with
  `cost budget exceeded` once `COST_BUDGET_USD` is crossed.
- **WebSocket board transport**: `GET /runs/{id}/ws` replays persisted
  events and streams live ones (Redis pub/sub, DB poll fallback); the
  frontend board uses it with SSE kept as a fallback.
- **Real external tools**: `youtube_search`/`youtube_trending` (YouTube Data
  API v3) and `web_search` (Tavily or SerpApi providers) feed ground truth
  into the trend, research, and competitor agent prompts (`gather_tools`),
  with best-effort degradation when keys are absent.
- **API-key auth (ADR-0002)**: hashed SHA-256 keys in a new `api_keys`
  table; mutating endpoints (project/run mutations, run creation, key
  management) require the `X-API-Key` header. Read-only GETs and SSE stay
  open. The first key is created via the **bootstrap rule** (allowed while
  the table is empty) or `BOOTSTRAP_API_KEY`; the Settings page creates,
  lists, copies, and revokes keys; the frontend stores the key in
  `localStorage` (migration `0004`).
- **Rate limiting** (`slowapi`, Redis-backed): keyed on API key, falling
  back to client IP; limits on run creation (`RATE_LIMIT_RUNS`), mutations
  (`RATE_LIMIT_MUTATIONS`), and key creation (`RATE_LIMIT_KEY_CREATE`).
  Counters live in Redis (`storage_uri = REDIS_URL`) so limits are
  restart-safe and shared across API workers; when Redis is unreachable the
  limiter degrades to a per-process in-memory store (probed with short
  timeouts) instead of failing closed.
- **Backend container runs migrations**: `docker/backend.Dockerfile` copies
  `alembic.ini` + `migrations/` and runs `alembic upgrade head` before
  starting, so the API never serves a stale schema on an existing database.
- **CI migrations step**: the backend job spins up a Postgres service and
  runs `alembic upgrade head` + `alembic check` on a throwaway database,
  covering the 0001→0004 chain.
- **Pagination**: `GET /projects` and `GET /projects/{id}/runs` return
  `{items, total, limit, offset}` (limit up to 100, newest first).
- **Soft-delete**: `DELETE /projects/{id}` tombstones via `deleted_at`;
  deleted projects disappear from listings and reject access.
- **Content-policy gate**: a quality review with `approved: false` fails
  the `upload` agent with a `blocked: quality approval required` error and
  ends the run `failed`.
- **Durable job queue**: pipeline runs execute on an **ARQ** worker
  (`worker.py`, compose service `worker`) instead of in-process background
  tasks. Redis is preferred; the API falls back to in-process execution when
  the queue is down.
- **Orchestrator state machine**: runs are idempotent and resumable —
  already-completed agents are skipped, failed runs resume from the failed
  agent, each agent is bounded by `AGENT_TIMEOUT_S`, and a circuit breaker
  (`CIRCUIT_BREAKER_THRESHOLD`) stops a run that keeps failing.
- **Idempotency keys**: `Idempotency-Key` header on run creation returns the
  existing run (unique per project+key).
- **Run versioning**: `POST /runs/{id}/rerun` creates a child run
  (`parent_run_id`, `version`).
- **Single-agent retry**: `POST /runs/{id}/agents/{name}/retry` regenerates
  one agent in place and resumes the run downstream (migration `0003`).
- **Cancellation**: `POST /runs/{id}/cancel` stops a run between agents;
  `cancelled` is a terminal status on the API, SSE, and frontend board.
- `contract_version` on `AgentResult`: every agent records the contract
  version its output was validated against, enabling schema evolution.
- `run_started` SSE event, emitted when a run transitions to `running`
  (previously only `agent_started` onward were emitted).
- `CORS_ORIGINS` setting; CORS is no longer `*` and reads allowed origins
  from the environment.
- Shared `CHANGELOG.md`; `shared/*.schema.json` now carry a `version`
  field (`1.0.0`).
- ADRs: `docs/adr/0001-job-queue.md` (ARQ), `docs/adr/0002-auth.md`
  (API keys now, OAuth in V3).
- Pre-commit hooks (ruff, pytest, eslint, prettier, tsc, end-of-file).
- CI (GitHub Actions): ruff + pytest, npm lint + build, shared-contract
  sync check, docker build, and a guard that `.env` never ships.

### Changed
- Datetimes are timezone-aware (`DateTime(timezone=True)` +
  `datetime.now(UTC)`) instead of naive `utcnow()`.
- Redis usage is pooled: one lazy process-wide client (`app/redis.py`)
  instead of a fresh connection per publish/subscribe.
- Pinned backend dependencies (`backend/requirements.lock.txt`).
- LLM client hardened: `HttpOptions` timeouts, retries with exponential
  backoff + jitter, markdown-fence stripping and JSON recovery
  (`app/pipeline/llm.py`).
- Real-mode prompts now pass the agent's Pydantic contract as
  `response_schema` for structural enforcement, embed only the prior
  outputs each agent declares it needs (`input_keys`), sanitize/truncate
  embedded data, and tell the model prior outputs are untrusted data
  (prompt-injection hardening).
- `AgentResult` gains `input_tokens`, `output_tokens`, `cost_usd`
  (migration `0002`), populated from Gemini usage metadata in real mode.
- `AgentResultOut` exposes the new fields; `contract_version` included.
- Tests: suite fast again — Redis is stubbed out in `tests/conftest.py`
  (publishes are no-ops, enqueue falls back in-process, SSE exercises its
  DB-polling fallback), 39 tests run in ~1.5s instead of ~135s. New coverage:
  `tests/test_llm.py`, `tests/test_runs_api.py`, `tests/test_security.py`,
  `tests/test_rate_limit.py`, `tests/test_pagination.py`,
  `tests/test_content_policy.py`.

### Fixed
- **CORS settings parsing** — `CORS_ORIGINS` in `.env` is a plain string
  (e.g. `http://localhost:3000`), but pydantic-settings JSON-decodes list
  fields before validators run, crashing the backend at startup with
  `SettingsError`. The setting now accepts a comma-separated list or a JSON
  array (`NoDecode` + a `mode="before"` validator).
- **Worker image**: `worker.py` was never copied into the backend Docker
  image, so the `worker` compose service crashed on startup with
  `No module named worker`; the file is now part of the image.
- **Frontend auth headers**: `frontend/lib/api.ts` spread `init.headers`
  over the base `X-API-Key`/`Content-Type` headers, so `POST .../runs`
  (Generate) dropped the API key and returned 401; per-call headers are now
  merged with the auth headers.

## [0.1.0] - 2026-08-04

### Added
- V1 skeleton: FastAPI backend, 10-agent mock pipeline, SSE event stream,
  Next.js dashboard, Docker Compose stack, shared JSON Schema contracts.
