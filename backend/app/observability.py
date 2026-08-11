"""Structured logging and request/run context plumbing.

Log records are JSON by default (`LOG_FORMAT=text` opts out) and carry
`request_id` and `run_id` from contextvars, so API and worker logs can be
correlated across processes. A small ASGI middleware issues a request id
(`X-Request-ID`, honoring an inbound one) and logs one access line per
request. Records are filtered so secrets (API keys, DSNs, auth headers)
never reach the logs, and oversized messages are truncated.
"""

import json
import logging
import re
import sys
import time
import uuid
from contextvars import ContextVar

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from app.config import get_settings

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)
run_id_var: ContextVar[str | None] = ContextVar("run_id", default=None)

_sentry_enabled = False

MAX_LOG_MESSAGE_LEN = 2000

_SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"cos_[A-Za-z0-9_\-]{16,}"),
    re.compile(r"(?i)(authorization|x-api-key)\s*[:=]\s*\S+"),
    re.compile(r"(?i)(password|passwd|secret|token|dsn)\s*[:=]\s*\S+"),
)


def redact(text: str) -> str:
    """Replace secret-looking substrings with a fixed marker."""
    for pattern in _SECRET_PATTERNS:
        text = pattern.sub("[REDACTED]", text)
    return text


def _truncate(text: str) -> str:
    if len(text) <= MAX_LOG_MESSAGE_LEN:
        return text
    return f"{text[:MAX_LOG_MESSAGE_LEN]}...[truncated {len(text) - MAX_LOG_MESSAGE_LEN} chars]"


class RedactFilter(logging.Filter):
    """Sanitize every record: secrets out, long messages shortened."""

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        cleaned = redact(_truncate(message))
        if cleaned != message:
            record.msg = cleaned
            record.args = ()
        return True


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        request_id = request_id_var.get()
        run_id = run_id_var.get()
        if request_id:
            payload["request_id"] = request_id
        if run_id:
            payload["run_id"] = run_id
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def setup_logging() -> None:
    """Configure the root logger once (idempotent)."""
    settings = get_settings()
    root = logging.getLogger()
    root.setLevel(settings.log_level.upper())
    if root.handlers:
        return
    handler = logging.StreamHandler(sys.stdout)
    handler.addFilter(RedactFilter())
    if settings.log_format == "text":
        handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
        )
    else:
        handler.setFormatter(JsonFormatter())
    root.addHandler(handler)


def setup_sentry() -> None:
    """Initialize Sentry when `SENTRY_DSN` is set; otherwise a no-op."""
    global _sentry_enabled
    settings = get_settings()
    if not settings.sentry_dsn:
        return
    import sentry_sdk
    from sentry_sdk.integrations.fastapi import FastApiIntegration
    from sentry_sdk.integrations.sqlalchemy import SqlalchemyIntegration

    sentry_sdk.init(
        dsn=settings.sentry_dsn,
        traces_sample_rate=settings.sentry_traces_sample_rate,
        send_default_pii=False,
        integrations=[FastApiIntegration(), SqlalchemyIntegration()],
    )
    _sentry_enabled = True
    logging.getLogger("app").info("sentry enabled")


def sentry_tag(key: str, value: object) -> None:
    """Attach a tag to the current Sentry scope (no-op when disabled)."""
    if not _sentry_enabled:
        return
    import sentry_sdk

    sentry_sdk.get_current_scope().set_tag(key, str(value))


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Issue/inherit a request id, expose it to logs, and log an access line."""

    async def dispatch(self, request: Request, call_next: object) -> Response:
        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:16]
        token = request_id_var.set(request_id)
        sentry_tag("request_id", request_id)
        started = time.perf_counter()
        try:
            response = await call_next(request)
            response.headers["X-Request-ID"] = request_id
            elapsed_ms = (time.perf_counter() - started) * 1000
            logging.getLogger("app.access").info(
                "%s %s %d %.1fms rid=%s",
                request.method,
                request.url.path,
                response.status_code,
                elapsed_ms,
                request_id,
            )
            return response
        finally:
            request_id_var.reset(token)
