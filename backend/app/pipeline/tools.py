"""Real external tools for trend/research/competitor agents (V2 milestone).

Every tool is best-effort: a missing API key or a failed call returns an
empty result and logs a warning, and the agent simply proceeds with less
grounding (LLM-only). Transient failures (network errors, 5xx, 429) are
retried with exponential backoff + jitter honoring ``Retry-After``/``backoff``
headers; provider quota responses are detected and NOT retried (the window
has to reset first). Real-mode agents embed tool findings into their prompts
via ``Agent.gather_tools``.
"""

import email.utils
import logging
import random
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import httpx

from app.config import get_settings
from app.pipeline.cache import tool_cache_get, tool_cache_set

logger = logging.getLogger(__name__)

YOUTUBE_API_URL = "https://www.googleapis.com/youtube/v3"
TIMEOUT_S = 8.0
MAX_RESULTS = 8

MAX_RETRIES = 3
BASE_BACKOFF_S = 1.5
MAX_BACKOFF_S = 8.0
RETRYABLE_STATUS = {429, 500, 502, 503, 504}
QUOTA_MARKERS = ("quota", "limit exceeded", "daily limit", "monthly limit")


class ToolProviderError(RuntimeError):
    """A provider call failed and will not be retried (4xx or retries spent)."""


class ToolQuotaError(ToolProviderError):
    """The provider's quota/rate window is exhausted; retrying is pointless."""


def _client() -> httpx.Client:
    return httpx.Client(timeout=TIMEOUT_S)


def _backoff(attempt: int, retry_after: float | None = None) -> float:
    if retry_after is not None:
        return min(retry_after, MAX_BACKOFF_S)
    return min(BASE_BACKOFF_S * (2**attempt), MAX_BACKOFF_S) + random.uniform(0, 0.5)


def _retry_after(response: httpx.Response) -> float | None:
    value = response.headers.get("Retry-After") or response.headers.get("backoff")
    if not value:
        return None
    try:
        return float(value)
    except ValueError:
        try:
            when = email.utils.parsedate_to_datetime(value)
            return max(0.0, (when - datetime.now(UTC)).total_seconds())
        except (TypeError, ValueError):
            return None


def _is_quota(response: httpx.Response) -> bool:
    if response.status_code not in (403, 429):
        return False
    body = (response.text or "").lower()
    return any(marker in body for marker in QUOTA_MARKERS)


def _request(method: str, url: str, *, tool: str = "unknown", **kwargs: object) -> httpx.Response:
    """HTTP call with retry/backoff for transient failures.

    Network errors, 5xx, and 429 are retried with exponential backoff +
    jitter (honoring ``Retry-After``/``backoff`` headers). Provider quota
    responses (403/429 bodies mentioning quota) raise ``ToolQuotaError``
    immediately — retrying is pointless until the window resets. Other 4xx
    raise ``ToolProviderError``. Callers treat both as best-effort misses.
    """
    from app.metrics import TOOLS
    from app.otel import span_error, start_span

    last_error: Exception | None = None
    span = start_span("tool.http", url=url[:500], tool=tool)
    try:
        for attempt in range(MAX_RETRIES):
            try:
                with _client() as client:
                    response = client.request(method, url, **kwargs)
            except httpx.HTTPError as exc:
                last_error = exc
                if attempt == MAX_RETRIES - 1:
                    break
                delay = _backoff(attempt)
                logger.warning(
                    "tool %s %s failed (attempt %d/%d): %s; retrying in %.1fs",
                    method,
                    url,
                    attempt + 1,
                    MAX_RETRIES,
                    exc,
                    delay,
                )
                time.sleep(delay)
                continue
            if response.status_code in RETRYABLE_STATUS:
                if _is_quota(response):
                    raise ToolQuotaError(f"{url} quota exhausted: HTTP {response.status_code}")
                if attempt == MAX_RETRIES - 1:
                    break
                delay = _backoff(attempt, _retry_after(response))
                logger.warning(
                    "tool %s %s -> %d (attempt %d/%d); retrying in %.1fs",
                    method,
                    url,
                    response.status_code,
                    attempt + 1,
                    MAX_RETRIES,
                    delay,
                )
                time.sleep(delay)
                continue
            if response.status_code >= 400:
                if _is_quota(response):
                    raise ToolQuotaError(f"{url} quota exhausted: HTTP {response.status_code}")
                raise ToolProviderError(f"{url} returned HTTP {response.status_code}")
            span.set_attribute("status", response.status_code)
            span.set_attribute("retries", attempt)
            TOOLS.labels(tool=tool, outcome="ok").inc()
            return response
        raise ToolProviderError(f"{url} failed after {MAX_RETRIES} attempts: {last_error}")
    except ToolQuotaError as exc:
        TOOLS.labels(tool=tool, outcome="quota").inc()
        span_error(span, exc)
        raise
    except Exception as exc:  # noqa: BLE001 - span error must not change behavior
        TOOLS.labels(tool=tool, outcome="error").inc()
        span_error(span, exc)
        raise
    finally:
        span.end()


def _with_cache(
    tool: str,
    params: dict[str, Any],
    call: Callable[[], list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    """Return a Redis-cached tool result when present, else run the live call
    and persist a truthy result. Failures on either side are best-effort."""
    cached = tool_cache_get(tool, params)
    if cached is not None:
        from app.metrics import CACHE_HITS

        CACHE_HITS.labels(kind="tool").inc()
        logger.info("%s tool cache hit: %s", tool, params)
        return cached
    results = call()
    if results:
        tool_cache_set(tool, params, results)
    return results


def youtube_search(
    query: str,
    max_results: int = MAX_RESULTS,
) -> list[dict[str, Any]]:
    """YouTube Data API v3 search. Returns compact video snippets."""
    if not get_settings().youtube_api_key:
        logger.warning("youtube tool skipped: YOUTUBE_API_KEY not set")
        return []
    return _with_cache(
        "youtube_search",
        {"query": query, "max_results": max_results},
        lambda: _youtube_search(query, max_results),
    )


def _youtube_search(query: str, max_results: int) -> list[dict[str, Any]]:
    try:
        response = _request(
            "GET",
            f"{YOUTUBE_API_URL}/search",
            tool="youtube_search",
            params={
                "part": "snippet",
                "q": query,
                "type": "video",
                "maxResults": max_results,
                "key": get_settings().youtube_api_key,
            },
        )
        items = response.json().get("items", [])
        videos = [
            {
                "title": item["snippet"]["title"],
                "channel": item["snippet"]["channelTitle"],
                "video_id": item["id"].get("videoId"),
                "published_at": item["snippet"].get("publishedAt"),
            }
            for item in items
            if item.get("id", {}).get("videoId")
        ]
        logger.info("youtube search %r -> %d results", query, len(videos))
        return videos
    except ToolQuotaError as exc:
        logger.warning("youtube search %r skipped (quota): %s", query, exc)
        return []
    except ToolProviderError as exc:  # noqa: BLE001 - tools are best-effort
        logger.warning("youtube search %r failed: %s", query, exc)
        return []


def youtube_trending(
    region_code: str = "US",
    max_results: int = MAX_RESULTS,
) -> list[dict[str, Any]]:
    """YouTube Data API v3 most-popular videos for a region."""
    if not get_settings().youtube_api_key:
        return []
    return _with_cache(
        "youtube_trending",
        {"region_code": region_code, "max_results": max_results},
        lambda: _youtube_trending(region_code, max_results),
    )


def _youtube_trending(region_code: str, max_results: int) -> list[dict[str, Any]]:
    try:
        response = _request(
            "GET",
            f"{YOUTUBE_API_URL}/videos",
            tool="youtube_trending",
            params={
                "part": "snippet,statistics",
                "chart": "mostPopular",
                "regionCode": region_code,
                "maxResults": max_results,
                "key": get_settings().youtube_api_key,
            },
        )
        items = response.json().get("items", [])
        videos = [
            {
                "title": item["snippet"]["title"],
                "channel": item["snippet"]["channelTitle"],
                "video_id": item["id"],
                "view_count": int(item.get("statistics", {}).get("viewCount", 0)),
            }
            for item in items
        ]
        logger.info("youtube trending %s -> %d results", region_code, len(videos))
        return videos
    except ToolQuotaError as exc:
        logger.warning("youtube trending %s skipped (quota): %s", region_code, exc)
        return []
    except ToolProviderError as exc:  # noqa: BLE001 - tools are best-effort
        logger.warning("youtube trending %s failed: %s", region_code, exc)
        return []


def web_search(
    query: str,
    max_results: int = MAX_RESULTS,
) -> list[dict[str, Any]]:
    """Provider-agnostic web search (tavily or serpapi, driven by env).

    Returns [{"title", "url", "snippet"}] or [] when unconfigured/failed.
    """
    settings = get_settings()
    if settings.web_search_provider == "tavily" and settings.web_search_api_key:
        provider = _tavily_search
    elif settings.web_search_provider == "serpapi" and settings.web_search_api_key:
        provider = _serpapi_search
    else:
        logger.warning("web search skipped: WEB_SEARCH_PROVIDER/API key not set")
        return []
    return _with_cache(
        "web_search",
        {"query": query, "max_results": max_results},
        lambda: provider(query, max_results),
    )


def _tavily_search(query: str, max_results: int) -> list[dict[str, Any]]:
    try:
        response = _request(
            "POST",
            "https://api.tavily.com/search",
            tool="web_search_tavily",
            json={
                "api_key": get_settings().web_search_api_key,
                "query": query,
                "max_results": max_results,
            },
        )
        results = response.json().get("results", [])
        items = [
            {
                "title": r.get("title", ""),
                "url": r.get("url", ""),
                "snippet": r.get("content", ""),
            }
            for r in results
        ]
        logger.info("tavily search %r -> %d results", query, len(items))
        return items
    except ToolQuotaError as exc:
        logger.warning("tavily search %r skipped (quota): %s", query, exc)
        return []
    except ToolProviderError as exc:  # noqa: BLE001 - tools are best-effort
        logger.warning("tavily search %r failed: %s", query, exc)
        return []


def _serpapi_search(query: str, max_results: int) -> list[dict[str, Any]]:
    try:
        response = _request(
            "GET",
            "https://serpapi.com/search.json",
            tool="web_search_serpapi",
            params={
                "engine": "google",
                "q": query,
                "num": max_results,
                "api_key": get_settings().web_search_api_key,
            },
        )
        results = response.json().get("organic_results", [])
        items = [
            {
                "title": r.get("title", ""),
                "url": r.get("link", ""),
                "snippet": r.get("snippet", ""),
            }
            for r in results
        ]
        logger.info("serpapi search %r -> %d results", query, len(items))
        return items
    except ToolQuotaError as exc:
        logger.warning("serpapi search %r skipped (quota): %s", query, exc)
        return []
    except ToolProviderError as exc:  # noqa: BLE001 - tools are best-effort
        logger.warning("serpapi search %r failed: %s", query, exc)
        return []
