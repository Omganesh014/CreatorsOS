"""Thin wrapper around Gemini for structured JSON output (real mode only).

Hardened for production: transport timeouts, retries with exponential
backoff and jitter, markdown-fence stripping, best-effort JSON recovery,
optional structural enforcement via ``response_schema``, and per-call token
usage that the orchestrator persists for cost tracking.
"""

import json
import logging
import random
import re
import time
from typing import Any

logger = logging.getLogger(__name__)

# gemini-2.5-flash list pricing, USD per 1M tokens (Jan 2026).
# Revisit when the model changes: <model> < $/1M tokens.
INPUT_TOKEN_RATE = 0.30 / 1_000_000
OUTPUT_TOKEN_RATE = 2.50 / 1_000_000

DEFAULT_TIMEOUT_MS = 120_000
MAX_RETRIES = 3
BASE_BACKOFF_S = 1.5

_FENCE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL | re.IGNORECASE)


class LLMError(RuntimeError):
    """A call to the LLM failed and was not recovered."""


def cost_usd(input_tokens: int, output_tokens: int) -> float:
    return input_tokens * INPUT_TOKEN_RATE + output_tokens * OUTPUT_TOKEN_RATE


class LLM:
    """Lazy-initialized Gemini client returning JSON-serializable dicts.

    Supports cheap/strong model routing: ``model_for(tier)`` maps a pipeline
    tier to a concrete model so simple classification uses the fast model
    while synthesis/critical-review stages use the stronger one.
    """

    def __init__(
        self,
        api_key: str,
        model: str,
        strong_model: str | None = None,
        timeout_ms: int = DEFAULT_TIMEOUT_MS,
        max_retries: int = MAX_RETRIES,
    ) -> None:
        self.api_key = api_key
        self.model = model
        self.strong_model = strong_model or model
        self.timeout_ms = timeout_ms
        self.max_retries = max_retries
        self._client: Any | None = None
        self.last_usage: Any | None = None

    def model_for(self, tier: str | None) -> str:
        """Resolve a model tier ("default" | "strong") to a concrete model."""
        if tier == "strong":
            return self.strong_model
        return self.model

    def _client_ref(self) -> Any:
        if self._client is None:
            from google import genai
            from google.genai import types

            self._client = genai.Client(
                api_key=self.api_key,
                http_options=types.HttpOptions(timeout=self.timeout_ms),
            )
        return self._client

    def json(self, prompt: str, schema: type | dict[str, Any] | None = None, model: str | None = None) -> dict[str, Any]:  # noqa: E501 - long public signature
        """Return a JSON dict for ``prompt``, retrying transient failures.

        ``schema`` (optional) is a Pydantic model class or JSON Schema dict
        passed as ``response_schema`` so Gemini enforces the shape.
        ``model`` overrides the default model for this call (model routing).
        """
        from app.metrics import LLM_CALLS, LLM_COST, LLM_TOKENS
        from app.otel import span_error, start_span

        span = start_span("llm.json", model=model or self.model, input_chars=len(prompt))
        last_error: Exception | None = None
        try:
            for attempt in range(self.max_retries):
                try:
                    result = self._generate_once(prompt, schema, model)
                    usage = getattr(self, "last_usage", None)
                    if usage is not None:
                        input_tokens = int(getattr(usage, "prompt_token_count", 0) or 0)
                        output_tokens = int(getattr(usage, "candidates_token_count", 0) or 0)
                        span.set_attribute("input_tokens", input_tokens)
                        span.set_attribute("output_tokens", output_tokens)
                        LLM_TOKENS.labels(type="input").inc(input_tokens)
                        LLM_TOKENS.labels(type="output").inc(output_tokens)
                        LLM_COST.inc(cost_usd(input_tokens, output_tokens))
                    return result
                except LLMError as exc:
                    LLM_CALLS.labels(model=model or self.model).inc()
                    last_error = exc
                    if attempt == self.max_retries - 1:
                        break
                    delay = BASE_BACKOFF_S * (2**attempt) + random.uniform(0, 0.5)
                    logger.warning(
                        "llm call failed (attempt %d/%d): %s; retrying in %.1fs",
                        attempt + 1,
                        self.max_retries,
                        exc,
                        delay,
                    )
                    time.sleep(delay)
            raise LLMError(f"LLM call failed after {self.max_retries} attempts: {last_error}")
        except Exception as exc:  # noqa: BLE001 - span error must not change behavior
            span_error(span, exc)
            raise
        finally:
            span.end()

    def _generate_once(
        self,
        prompt: str,
        schema: type | dict[str, Any] | None,
        model: str | None = None,
    ) -> dict[str, Any]:
        client = self._client_ref()
        config: dict[str, Any] = {"response_mime_type": "application/json"}
        if schema is not None:
            config["response_schema"] = schema
        try:
            response = client.models.generate_content(
                model=model or self.model,
                contents=prompt,
                config=config,
            )
        except Exception as exc:  # noqa: BLE001 - normalize every transport failure
            raise LLMError(f"transport error: {exc}") from exc

        text = (response.text or "").strip()
        if not text:
            raise LLMError("Gemini returned an empty response")

        parsed = self._parse_json(text)
        self.last_usage = response.usage_metadata
        return parsed

    @staticmethod
    def _parse_json(text: str) -> dict[str, Any]:
        """Parse model output: strip fences, then recover the first {...} block."""
        match = _FENCE.match(text.strip())
        if match:
            text = match.group(1)
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            start, end = text.find("{"), text.rfind("}")
            if start == -1 or end <= start:
                raise LLMError("LLM output is not JSON") from None
            try:
                parsed = json.loads(text[start : end + 1])
            except json.JSONDecodeError as exc:
                raise LLMError(f"LLM output is not JSON: {exc}") from exc
        if not isinstance(parsed, dict):
            raise LLMError("LLM did not return a JSON object")
        return parsed
