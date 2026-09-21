"""ARQ worker entrypoint.

Run with ``python -m worker`` (see docker/backend worker service). Executes
``run_pipeline`` jobs.

Durability guarantees:
- Transient infra failures (Redis/SQLAlchemy connection flaps, network timeouts)
  re-enqueue the job via ``Retry`` with a backoff, up to ``MAX_TRIES`` total
  attempts. Resume is safe because the orchestrator checkpoints at the last
  completed agent.
- Any final failure (non-transient error, or retries exhausted) is recorded as
  a dead-letter entry in Redis (``arq:deadletter``) before the job finishes,
  so operators can inspect root causes beyond ARQ's result TTL.
- Worker-crash retries are handled by ARQ itself (``retry_jobs=True``).
"""

import asyncio
import inspect
import json
import logging
import os
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from arq import Worker
from arq.connections import RedisSettings
from arq.worker import Function, Retry

from app.api.system import HEALTH_CHECK_KEY, QUEUE_KEY
from app.config import get_settings
from app.metrics import DEAD_LETTER, QUEUE_PENDING, REDIS_AVAILABLE, WORKER_ALIVE
from app.observability import setup_logging, setup_sentry
from app.otel import setup_otel
from app.pipeline.orchestrator import run_pipeline

setup_logging()
setup_otel()
setup_sentry()

logger = logging.getLogger("worker")

JOB_TIMEOUT_S = 900.0
KEEP_RESULT_S = 3600.0
MAX_TRIES = 3
DEAD_LETTER_KEY = "arq:deadletter"
DEAD_LETTER_TTL_S = 30 * 24 * 3600  # 30 days
RETRY_DEFER_MULTIPLIER_S = 10.0
METRICS_INTERVAL_S = 15.0


def is_transient(exc: BaseException) -> bool:
    """True for errors worth retrying the whole job (infra flaps only)."""
    from redis.exceptions import RedisError
    from sqlalchemy.exc import OperationalError

    if isinstance(exc, (ConnectionError, TimeoutError, RedisError, OperationalError)):
        return True
    return isinstance(exc, OSError) and not isinstance(exc, BlockingIOError)


async def _write_dead_letter(
    ctx: Mapping[str, Any],
    run_id: str,
    exc: BaseException,
    *,
    job_try: int,
) -> None:
    """Record a job's final failure in Redis; never raises."""
    redis = ctx.get("redis")
    if redis is None:
        return
    record = {
        "job_id": ctx.get("job_id"),
        "run_id": run_id,
        "job_try": job_try,
        "error_type": type(exc).__name__,
        "error": str(exc)[:2000],
        "at": datetime.now(UTC).isoformat(),
    }
    try:
        res = redis.lpush(DEAD_LETTER_KEY, json.dumps(record, default=str))
        if inspect.isawaitable(res):
            await res
        exp = redis.expire(DEAD_LETTER_KEY, DEAD_LETTER_TTL_S)
        if inspect.isawaitable(exp):
            await exp
    except Exception as dl_exc:  # noqa: BLE001 - dead-letter must never mask the error
        logger.warning("failed to write dead-letter for run %s: %s", run_id, dl_exc)


async def run_pipeline_job(
    ctx: dict[str, Any],
    run_id: str,
    project_config: dict[str, Any],
    *,
    resume_from: str | None = None,
) -> bytes:
    from app.otel import span_error, start_span

    job_try = int(ctx.get("job_try") or 1)
    span = start_span("run_pipeline_job", run_id=run_id, job_try=job_try)
    try:
        await asyncio.to_thread(run_pipeline, run_id, project_config, resume_from=resume_from)
    except Exception as exc:  # noqa: BLE001 - classify, then re-raise
        span_error(span, exc)
        if is_transient(exc):
            defer = RETRY_DEFER_MULTIPLIER_S * job_try
            logger.warning(
                "run %s attempt %d hit transient error %s: %s retrying in %.0fs",
                run_id, job_try, type(exc).__name__, exc, defer,
            )
            raise Retry(defer=defer) from exc
        logger.error(
            "run %s failed permanently on attempt %d (%s: %s)",
            run_id, job_try, type(exc).__name__, exc,
        )
        await _write_dead_letter(ctx, run_id, exc, job_try=job_try)
        raise
    finally:
        span.end()
    return b"ok"


async def _refresh_metrics(redis: Any) -> None:
    """One pass of gauge refresh; never raises."""
    try:
        health = await redis.get(HEALTH_CHECK_KEY)
        WORKER_ALIVE.set(1 if health else 0)
        QUEUE_PENDING.set(await redis.zcard(QUEUE_KEY) or 0)
        DEAD_LETTER.set(await redis.llen(DEAD_LETTER_KEY) or 0)
        REDIS_AVAILABLE.set(1)
    except Exception as exc:  # noqa: BLE001 - gauges degrade, never crash
        REDIS_AVAILABLE.set(0)
        logger.warning("metrics gauge refresh failed: %s", exc)


async def _metrics_loop(redis: Any) -> None:
    """Keep Prometheus gauges current: worker liveness, queue, dead letters."""
    from prometheus_client import start_http_server

    port = int(os.environ.get("METRICS_PORT", "8001"))
    try:
        start_http_server(port, addr="0.0.0.0")
    except OSError as exc:
        logger.warning("metrics server on :%d unavailable: %s", port, exc)
    while True:
        await asyncio.sleep(METRICS_INTERVAL_S)
        await _refresh_metrics(redis)


async def startup(ctx: dict[str, Any]) -> None:
    asyncio.get_running_loop().create_task(_metrics_loop(ctx["redis"]))


def build_worker() -> Worker:
    settings = get_settings()
    return Worker(
        functions=[
            Function(
                name="run_pipeline_job",
                coroutine=run_pipeline_job,
                timeout_s=JOB_TIMEOUT_S,
                keep_result_s=KEEP_RESULT_S,
                keep_result_forever=False,
                max_tries=MAX_TRIES,
            )
        ],
        redis_settings=RedisSettings.from_dsn(settings.redis_url),
        max_jobs=4,
        job_timeout=JOB_TIMEOUT_S,
        on_startup=startup,
        retry_jobs=True,
        health_check_interval=60,
        health_check_key="arq:health",
    )


if __name__ == "__main__":
    build_worker().run()
