"""Publish pipeline events to Redis pub/sub so SSE endpoints can relay them."""

import json
import logging
from typing import Any

from app.redis import get_redis

logger = logging.getLogger(__name__)


def publish_run_event(run_id: str, event: dict[str, Any]) -> None:
    """Best-effort publish. Redis being down never crashes the pipeline —
    SSE falls back to polling the database."""
    client = get_redis()
    if client is None:
        logger.warning("redis publish skipped for run %s (SSE will poll DB)", run_id)
        return
    try:
        client.publish(f"run:{run_id}", json.dumps(event, default=str))
    except Exception as exc:  # noqa: BLE001 - deliberately broad, best-effort
        logger.warning("redis publish failed for run %s: %s (SSE will poll DB)", run_id, exc)
