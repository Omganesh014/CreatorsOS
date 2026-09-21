"""Operational surfaces: worker heartbeat and queue depth via Redis."""

import re
from typing import Any

from fastapi import APIRouter, Depends

from app.auth import require_principal
from app.redis import get_redis
from app.schemas import WorkerHealth

router = APIRouter(prefix="/system", tags=["system"])

HEALTH_CHECK_KEY = "arq:health"
QUEUE_KEY = "arq:queue"
IN_PROGRESS_PREFIX = "arq:in-progress:*"
DEAD_LETTER_KEY = "arq:deadletter"

# ARQ writes e.g. "Aug-05 12:34:56 j_complete=0 j_failed=0 j_retried=0 j_ongoing=2 queued=1"
_HEARTBEAT_RE = re.compile(
    r"j_complete=(\d+) j_failed=(\d+) j_retried=(\d+) j_ongoing=(\d+) queued=(\d+)"
)


def _parse_heartbeat(info: str) -> tuple[str | None, dict[str, int]]:
    match = _HEARTBEAT_RE.search(info)
    if match is None:
        return None, {}
    counts = {
        "jobs_complete": int(match.group(1)),
        "jobs_failed": int(match.group(2)),
        "jobs_retried": int(match.group(3)),
        "jobs_running": int(match.group(4)),
    }
    return info[:15], counts


@router.get("/worker", response_model=WorkerHealth)
def worker_health(principal: object = Depends(require_principal)) -> WorkerHealth:
    """Report whether the worker is beating and how backed up the queue is.

    ``alive`` is true while ARQ's heartbeat key exists (it has a ~60s TTL).
    All fields are best-effort: without Redis they simply report zero/false.
    """
    redis: Any | None = get_redis()
    if redis is None:
        return WorkerHealth(alive=False)

    payload = WorkerHealth(alive=False)
    try:
        info = redis.get(HEALTH_CHECK_KEY)
        if info:
            heartbeat, counts = _parse_heartbeat(info.decode())
            payload = WorkerHealth(
                alive=True,
                last_heartbeat=heartbeat,
                queue_pending=int(redis.zcard(QUEUE_KEY) or 0),
                dead_letter=int(redis.llen(DEAD_LETTER_KEY) or 0),
                **counts,
            )
        else:
            payload.queue_pending = int(redis.zcard(QUEUE_KEY) or 0)
            payload.dead_letter = int(redis.llen(DEAD_LETTER_KEY) or 0)
    except Exception:  # noqa: BLE001 - health endpoints must degrade, never throw
        return WorkerHealth(alive=False)
    return payload
