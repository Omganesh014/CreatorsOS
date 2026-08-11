"""Best-effort ARQ enqueue: queue is preferred, in-process fallback otherwise."""

import logging
from typing import Any

from app.config import get_settings

logger = logging.getLogger(__name__)


async def enqueue_run(
    run_id: str,
    project_config: dict[str, Any],
    *,
    resume_from: str | None = None,
) -> bool:
    """Enqueue a pipeline run on ARQ. Returns True if queued.

    If the queue (Redis) is unreachable, returns False so the caller can fall
    back to in-process execution; never raises.
    """
    settings = get_settings()
    try:
        from arq import create_pool
        from arq.connections import RedisSettings

        pool = await create_pool(RedisSettings.from_dsn(settings.redis_url))
        try:
            await pool.enqueue_job(
                "run_pipeline_job", run_id, project_config, resume_from=resume_from
            )
            return True
        finally:
            await pool.aclose()
    except Exception as exc:  # noqa: BLE001 - queue down must never break the API
        logger.warning("queue unavailable for run %s (%s); falling back in-process", run_id, exc)
        return False
