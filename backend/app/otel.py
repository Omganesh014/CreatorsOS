"""OpenTelemetry setup, strictly env-gated.

Nothing is instrumented and no exporter is started unless
``OTEL_EXPORTER_OTLP_ENDPOINT`` is set, so the default run (bare
``docker compose up`` or tests) has zero telemetry overhead. When enabled,
FastAPI/SQLAlchemy/Redis/HTTPX instrumentations auto-wrap their libraries and
the pipeline modules add manual spans carrying ``run_id``/``request_id``
context, correlating API, worker, and provider activity in one trace.
"""

import logging
from typing import Any

from app.observability import request_id_var, run_id_var

logger = logging.getLogger(__name__)

_configured: bool = False


def setup_otel(app: Any | None = None) -> bool:
    """Initialize tracing once. Returns True when telemetry is active."""
    import os

    global _configured
    endpoint = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT")
    if not endpoint:
        return False
    if _configured:
        if app is not None:
            instrument_fastapi(app)
        return True

    from opentelemetry import trace
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    from app.config import get_settings

    settings = get_settings()
    provider = TracerProvider(
        resource=Resource.create(
            {
                "service.name": os.environ.get("OTEL_SERVICE_NAME", "creatoros-backend"),
                "service.version": settings.app_version,
            }
        )
    )
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint)))
    trace.set_tracer_provider(provider)

    _instrument_libraries()
    _configured = True
    if app is not None:
        instrument_fastapi(app)
    logger.info("opentelemetry enabled: exporting to %s", endpoint)
    return True


def instrument_fastapi(app: Any) -> None:
    """Instrument a FastAPI app for HTTP traces (after the app exists)."""
    if not _configured:
        return
    try:
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

        FastAPIInstrumentor.instrument_app(app)
    except Exception:  # noqa: BLE001 - telemetry must never break the app
        logger.warning("fastapi instrumentation failed", exc_info=True)


def _instrument_libraries() -> None:
    from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
    from opentelemetry.instrumentation.redis import RedisInstrumentor
    from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor

    for instrumentor in (HTTPXClientInstrumentor(), RedisInstrumentor()):
        try:
            instrumentor.instrument()
        except Exception:  # noqa: BLE001
            logger.warning("%s failed", instrumentor.__class__.__name__, exc_info=True)
    try:
        from app.db import get_engine

        SQLAlchemyInstrumentor().instrument(engine=get_engine())
    except Exception:  # noqa: BLE001
        logger.warning("sqlalchemy instrumentation failed", exc_info=True)


def tracer(name: str = "creatoros") -> Any:
    """Return a tracer (no-op when OTel is disabled)."""
    from opentelemetry import trace

    return trace.get_tracer(name)


def set_run_attributes(span: Any, run_id: str | None = None, **attrs: Any) -> None:
    """Attach correlation attributes (run_id, request_id, extras) to a span."""
    if span is None or not span.is_recording():
        return
    attributes: dict[str, Any] = dict(attrs)
    request_id = request_id_var.get()
    if request_id:
        attributes["request_id"] = request_id
    if run_id is None:
        run_id = run_id_var.get()
    if run_id:
        attributes["run_id"] = run_id
    span.set_attributes(attributes)


def start_span(name: str, **attrs: Any) -> Any:
    """Start a non-current span with correlation attributes attached.

    Spans are attribute-correlated (run_id/request_id) rather than
    parent-child chained, because agent work runs in worker threads where
    the trace context does not propagate. Cheap no-op when OTel is off.
    (The SDK 1.44 ``start_span`` returns an already-started span.)
    """
    span = tracer().start_span(name)
    set_run_attributes(span, **attrs)
    return span


def span_error(span: Any, exc: BaseException) -> None:
    """Mark a span failed with the exception message (truncated)."""
    if span is None or not span.is_recording():
        return
    try:
        from opentelemetry.trace import Status, StatusCode

        span.record_exception(exc)
        span.set_status(Status(StatusCode.ERROR, str(exc)[:500]))
    except Exception:  # noqa: BLE001 - telemetry must never break the app
        logger.warning("failed to record span error", exc_info=True)
