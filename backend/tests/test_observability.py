"""Log hygiene: secrets redacted, long messages truncated, context attached."""

import json
import logging

from app.observability import (
    JsonFormatter,
    RedactFilter,
    redact,
    request_id_var,
    run_id_var,
)


def test_redact_masks_api_keys() -> None:
    assert "cos_" not in redact("key=cos_jPeE2qnZjTzSHkrSiECyvW8n8jBGFH5jYNzCdR-orNg")


def test_redact_masks_auth_headers_and_dsn() -> None:
    assert "[REDACTED]" in redact('Authorization: Bearer xyz')
    assert "[REDACTED]" in redact("X-API-Key: abc123")
    assert "[REDACTED]" in redact("DSN: https://user:pass@sentry.example/1")


def test_redact_leaves_plain_messages_alone() -> None:
    assert redact("run 1 failed: provider timeout") == "run 1 failed: provider timeout"


def test_redact_filter_applies_to_records() -> None:
    record = logging.LogRecord(
        "t", logging.INFO, __file__, 1, "secret cos_key_1234567890abcdef", (), None
    )
    assert RedactFilter().filter(record) is True
    assert record.getMessage() == "secret [REDACTED]"


def test_redact_filter_truncates_long_messages() -> None:
    message = "x" * 5000
    record = logging.LogRecord("t", logging.INFO, __file__, 1, message, (), None)
    RedactFilter().filter(record)
    rendered = record.getMessage()
    assert len(rendered) < 2100
    assert "[truncated" in rendered


def test_json_formatter_attaches_request_and_run_ids() -> None:
    req_token = request_id_var.set("req-1")
    run_token = run_id_var.set("run-1")
    try:
        record = logging.LogRecord("t", logging.INFO, __file__, 1, "hello", (), None)
        payload = json.loads(JsonFormatter().format(record))
        assert payload["request_id"] == "req-1"
        assert payload["run_id"] == "run-1"
        assert payload["message"] == "hello"
    finally:
        request_id_var.reset(req_token)
        run_id_var.reset(run_token)
