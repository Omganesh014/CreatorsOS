"""Shared Redis client: lazy singleton with pooling.

Created once per process; callers must treat ``get_redis()`` as best-effort
and catch exceptions, because the client only fails lazily at call time.
"""

import logging
from typing import Any

from app.config import get_settings

logger = logging.getLogger(__name__)

_client: Any | None = None


def get_redis() -> Any | None:
    """Return the process-wide Redis client, or None if unavailable."""
    global _client
    if _client is not None:
        return _client
    try:
        from redis import Redis

        settings = get_settings()
        _client = Redis.from_url(
            settings.redis_url,
            socket_connect_timeout=1,
            socket_timeout=2,
        )
        return _client
    except Exception as exc:  # noqa: BLE001 - never crash because Redis is down
        logger.warning("redis unavailable: %s", exc)
        return None
