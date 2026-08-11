"""Redis-backed agent result cache: dedupes expensive LLM calls.

Keys are content-addressed: the digest covers the agent name, the project
config, and the exact prior-output window the agent declares it needs
(`input_keys`). Any input change yields a different key, so stale results
are never reused and no explicit invalidation is needed — a retry or rerun
with different upstream outputs naturally misses. Enabled only when
Redis is reachable and `RESULT_CACHE_ENABLED` is true; never raises.
"""

import hashlib
import json
import logging
from typing import Any

from app.config import get_settings
from app.redis import get_redis

logger = logging.getLogger(__name__)


def _digest(agent: str, config: dict[str, Any], windowed: dict[str, Any]) -> str:
    blob = json.dumps(
        {"agent": agent, "config": config, "context": windowed},
        sort_keys=True,
        default=str,
    )
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _key(agent: str, digest: str) -> str:
    return f"agentresult:{agent}:{digest}"


def cache_get(
    agent: str,
    config: dict[str, Any],
    windowed: dict[str, Any],
) -> dict[str, Any] | None:
    """Return a cached agent output, or None on miss/unavailable Redis."""
    if not get_settings().result_cache_enabled:
        return None
    client = get_redis()
    if client is None:
        return None
    try:
        raw = client.get(_key(agent, _digest(agent, config, windowed)))
        if raw is None:
            return None
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else None
    except Exception as exc:  # noqa: BLE001 - cache failures must never break the pipeline
        logger.warning("cache read failed for agent %s: %s", agent, exc)
        return None


def cache_set(
    agent: str,
    config: dict[str, Any],
    windowed: dict[str, Any],
    output: dict[str, Any],
) -> None:
    """Persist an agent output under its content digest (best-effort)."""
    if not get_settings().result_cache_enabled:
        return
    client = get_redis()
    if client is None:
        return
    try:
        client.set(
            _key(agent, _digest(agent, config, windowed)),
            json.dumps(output, default=str),
            ex=get_settings().result_cache_ttl,
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("cache write failed for agent %s: %s", agent, exc)


def _tool_digest(tool: str, params: dict[str, Any]) -> str:
    blob = json.dumps({"tool": tool, "params": params}, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _tool_key(tool: str, digest: str) -> str:
    return f"toolresult:{tool}:{digest}"


def tool_cache_get(tool: str, params: dict[str, Any]) -> Any | None:
    """Return a cached external-tool result (YouTube/search), or None on
    miss/unavailable Redis. Params are content-addressed, so changing the
    query or region naturally misses."""
    if not get_settings().result_cache_enabled:
        return None
    client = get_redis()
    if client is None:
        return None
    try:
        raw = client.get(_tool_key(tool, _tool_digest(tool, params)))
        if raw is None:
            return None
        return json.loads(raw)
    except Exception as exc:  # noqa: BLE001 - cache failures must never break the pipeline
        logger.warning("tool cache read failed for %s: %s", tool, exc)
        return None


def tool_cache_set(
    tool: str, params: dict[str, Any], results: list[dict[str, Any]]
) -> None:
    """Persist an external-tool result under its content digest (best-effort)."""
    if not get_settings().result_cache_enabled:
        return
    client = get_redis()
    if client is None:
        return
    try:
        client.set(
            _tool_key(tool, _tool_digest(tool, params)),
            json.dumps(results, default=str),
            ex=get_settings().tool_cache_ttl,
        )
    except Exception as exc:  # noqa: BLE001 - cache failures must never break the pipeline
        logger.warning("tool cache write failed for %s: %s", tool, exc)
