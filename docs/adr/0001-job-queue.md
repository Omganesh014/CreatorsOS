# ADR-0001: Job queue for pipeline execution

**Status:** Accepted
**Date:** 2026-08-04
**Applies to:** Backend pipeline execution (V2 milestone)

## Context

V1 runs the 10-agent pipeline as a FastAPI `BackgroundTasks` callback. That
works for a demo but has real limits:

- Runs are in-process: a worker restart loses an in-flight run with no way
  to resume.
- No retries, timeouts, or cancellation at the queue level.
- No horizontal scaling: multiple uvicorn workers each run the same
  background task independently.
- Mock mode uses a blocking `time.sleep`, occupying a threadpool worker.

`REDIS_URL` already exists in the environment contract, reserved for this.

## Decision

Replace `BackgroundTasks` with **ARQ** (`arq`), the async Redis task queue:

- The pipeline already runs on asyncio (FastAPI) and Redis is already in the
  compose stack — ARQ adds no new infrastructure.
- ARQ jobs are retryable (`max_tries`, backoff), time-bounded
  (`timeout`), and survive restarts because jobs persist in Redis.
- One worker process is a single `arq.Worker`; scaling is horizontal.

Celery was considered and rejected: its broker/celery-beat/monitoring
ecosystem is more than this pipeline needs, and it would add a second
dependency family (kombu/celery) over the already-present Redis client.

## Consequences

- New `worker.py` entrypoint + compose service (`worker`), and an
  `enqueue_run` helper replacing `background_tasks.add_task`.
- Orchestrator refactored from the hardcoded loop to an explicit state
  machine with checkpoint/resume (Phase 2).
- SSE keeps its DB-polling fallback, so queue scheduling adds no new
  frontend coupling.
