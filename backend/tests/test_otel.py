"""OTel: strictly no-op without an endpoint; spans carry run context when on.

Note on ordering: the SDK 1.44 ``set_tracer_provider`` refuses to override an
already-set provider, so the noop test must run before any test configures
one, and tests that need their own tracing patch ``otel.tracer`` instead of
touching the global provider.
"""

from unittest.mock import patch

from app import otel
from app.observability import request_id_var, run_id_var


def test_start_span_noop_returns_valid_span_without_otel(monkeypatch) -> None:
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)
    span = otel.start_span("test.op", run_id="r1", agent="trends")
    assert span.is_recording() is False
    span.end()
    otel.span_error(span, ValueError("boom"))


def test_start_span_carries_correlation_attributes() -> None:
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.trace import StatusCode

    provider = TracerProvider()
    captured: list = []

    class _Exporter:
        def export(self, spans, timeout_millis: float = 100) -> None:
            captured.extend(spans)
            return None

        def shutdown(self) -> None:
            return None

        def force_flush(self, timeout_millis: float = 100) -> bool:
            return True

    provider.add_span_processor(SimpleSpanProcessor(_Exporter()))

    run_token = run_id_var.set("run-9")
    req_token = request_id_var.set("req-9")
    try:
        with patch("app.otel.tracer", lambda name="creatoros": provider.get_tracer(name)):
            span = otel.start_span("llm.json", model="gemini-x", input_chars=42)
            span.set_attribute("input_tokens", 7)
            otel.span_error(span, ValueError("provider timeout"))
            span.end()
    finally:
        run_id_var.reset(run_token)
        request_id_var.reset(req_token)

    assert captured, "span must be exported"
    attrs = dict(captured[0].attributes)
    assert attrs["run_id"] == "run-9"
    assert attrs["request_id"] == "req-9"
    assert attrs["model"] == "gemini-x"
    assert attrs["input_tokens"] == 7
    assert captured[0].status.status_code is StatusCode.ERROR


def test_setup_otel_noop_without_endpoint(monkeypatch) -> None:
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)
    assert otel.setup_otel() is False


def test_setup_otel_with_endpoint_uses_settings_app_version(monkeypatch) -> None:
    """Regression: setup_otel once crashed on `settings.app_version`, which
    did not exist on Settings. With an endpoint set it must configure a
    provider carrying the version without raising. Kept last: it installs
    the global TracerProvider, which SDK 1.44 refuses to replace."""
    from opentelemetry import trace

    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://127.0.0.1:4318")
    monkeypatch.setenv("OTEL_SERVICE_NAME", "creatoros-test")
    try:
        with patch.object(otel, "_configured", False):
            assert otel.setup_otel() is True
            provider = trace.get_tracer_provider()
            assert provider.resource.attributes["service.version"] == "0.1.0"
            assert provider.resource.attributes["service.name"] == "creatoros-test"
    finally:
        otel._configured = False
        provider = trace.get_tracer_provider()
        if hasattr(provider, "shutdown"):
            provider.shutdown()

