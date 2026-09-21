"""Multi-provider LLM abstraction supporting Gemini, OpenAI, and Groq.

Hardened for production: transport timeouts, retries with exponential
backoff and jitter, markdown-fence stripping, best-effort JSON recovery,
optional structural enforcement via ``response_schema``, and per-call token
usage and cost tracking persisted for observability.
"""

import json
import logging
import random
import re
import time
from abc import ABC, abstractmethod
from types import SimpleNamespace
from typing import Any

logger = logging.getLogger(__name__)

DEFAULT_TIMEOUT_MS = 120_000
MAX_RETRIES = 3
BASE_BACKOFF_S = 1.5

_FENCE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL | re.IGNORECASE)

# Pricing per 1M tokens (USD)
PRICING_TABLE: dict[str, dict[str, tuple[float, float]]] = {
    "gemini": {
        "gemini-2.5-flash": (0.30, 2.50),
        "gemini-2.5-pro": (1.25, 5.00),
        "default": (0.30, 2.50),
    },
    "openai": {
        "gpt-4o": (2.50, 10.00),
        "gpt-4o-mini": (0.15, 0.60),
        "default": (2.50, 10.00),
    },
    "groq": {
        "llama-3.3-70b-versatile": (0.59, 0.79),
        "llama-3.1-8b-instant": (0.05, 0.08),
        "default": (0.59, 0.79),
    },
}


class LLMError(RuntimeError):
    """A call to the LLM failed and was not recovered."""


def cost_usd(
    input_tokens: int,
    output_tokens: int,
    provider: str = "gemini",
    model: str = "",
) -> float:
    """Calculate token cost in USD according to provider and model rates."""
    provider_rates = PRICING_TABLE.get(provider.lower(), PRICING_TABLE["gemini"])
    model_rate = provider_rates.get(model.lower(), provider_rates.get("default", (0.30, 2.50)))
    in_rate, out_rate = model_rate
    return (input_tokens * in_rate + output_tokens * out_rate) / 1_000_000


def parse_json_object(text: str) -> dict[str, Any]:
    """Parse model output: strip fences, then recover the first {...} block."""
    stripped = text.strip()
    match = _FENCE.match(stripped)
    if match:
        stripped = match.group(1).strip()
    try:
        parsed = json.loads(stripped)
    except json.JSONDecodeError:
        start, end = stripped.find("{"), stripped.rfind("}")
        if start == -1 or end <= start:
            raise LLMError("LLM output is not JSON") from None
        try:
            parsed = json.loads(stripped[start : end + 1])
        except json.JSONDecodeError as exc:
            raise LLMError(f"LLM output is not JSON: {exc}") from exc
    if not isinstance(parsed, dict):
        raise LLMError("LLM did not return a JSON object")
    return parsed


class BaseLLMProvider(ABC):
    """Abstract base for LLM backends."""

    @abstractmethod
    def generate(
        self,
        prompt: str,
        schema: type | dict[str, Any] | None,
        model: str,
    ) -> tuple[dict[str, Any], int, int]:
        """Execute one prompt completion.

        Returns (parsed_json_dict, input_tokens, output_tokens).
        """


class GeminiProvider(BaseLLMProvider):
    """Google Gemini GenAI SDK provider."""

    def __init__(self, api_key: str, model: str, timeout_ms: int = DEFAULT_TIMEOUT_MS) -> None:
        self.api_key = api_key
        self.model = model
        self.timeout_ms = timeout_ms
        self._client: Any | None = None

    def _get_client(self) -> Any:
        if self._client is None:
            from google import genai
            from google.genai import types

            self._client = genai.Client(
                api_key=self.api_key,
                http_options=types.HttpOptions(timeout=self.timeout_ms),
            )
        return self._client

    def generate(
        self,
        prompt: str,
        schema: type | dict[str, Any] | None,
        model: str,
    ) -> tuple[dict[str, Any], int, int]:
        client = self._get_client()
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

        parsed = parse_json_object(text)
        usage = response.usage_metadata
        in_tok = int(getattr(usage, "prompt_token_count", 0) or 0)
        out_tok = int(getattr(usage, "candidates_token_count", 0) or 0)
        return parsed, in_tok, out_tok


class OpenAICompatibleProvider(BaseLLMProvider):
    """HTTPX-based client for OpenAI-compatible chat completion endpoints."""

    def __init__(
        self,
        api_key: str,
        base_url: str,
        model: str,
        provider_name: str,
        timeout_ms: int = DEFAULT_TIMEOUT_MS,
    ) -> None:
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.provider_name = provider_name
        self.timeout_s = timeout_ms / 1000.0

    def generate(
        self,
        prompt: str,
        schema: type | dict[str, Any] | None,
        model: str,
    ) -> tuple[dict[str, Any], int, int]:
        import httpx

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        # Embed schema instruction if provided
        system_msg = (
            "You are a specialized AI agent in an automated video production pipeline. "
            "Always return strictly valid JSON conforming to the requested schema. "
            "Do not include explanation outside the JSON object."
        )
        if schema is not None:
            if isinstance(schema, dict):
                schema_dict = schema
            else:
                schema_dict = getattr(schema, "model_json_schema", lambda: {})()
            system_msg += f"\nRequired JSON Schema:\n{json.dumps(schema_dict)}"

        payload: dict[str, Any] = {
            "model": model or self.model,
            "messages": [
                {"role": "system", "content": system_msg},
                {"role": "user", "content": prompt},
            ],
            "response_format": {"type": "json_object"},
        }

        url = f"{self.base_url}/chat/completions"
        try:
            with httpx.Client(timeout=self.timeout_s) as client:
                resp = client.post(url, headers=headers, json=payload)
        except Exception as exc:  # noqa: BLE001
            raise LLMError(f"{self.provider_name} network transport error: {exc}") from exc

        if resp.status_code != 200:
            raise LLMError(f"{self.provider_name} API error {resp.status_code}: {resp.text[:300]}")

        data = resp.json()
        choices = data.get("choices", [])
        if not choices:
            raise LLMError(f"{self.provider_name} returned no choices in response")

        text = choices[0].get("message", {}).get("content", "")
        parsed = parse_json_object(text)

        usage = data.get("usage", {})
        in_tok = int(usage.get("prompt_tokens", 0) or 0)
        out_tok = int(usage.get("completion_tokens", 0) or 0)
        return parsed, in_tok, out_tok


class OpenAIProvider(OpenAICompatibleProvider):
    """OpenAI API provider."""

    def __init__(
        self,
        api_key: str,
        model: str = "gpt-4o",
        timeout_ms: int = DEFAULT_TIMEOUT_MS,
    ) -> None:
        super().__init__(
            api_key=api_key,
            base_url="https://api.openai.com/v1",
            model=model,
            provider_name="OpenAI",
            timeout_ms=timeout_ms,
        )


class GroqProvider(OpenAICompatibleProvider):
    """Groq fast inference provider."""

    def __init__(
        self,
        api_key: str,
        model: str = "llama-3.3-70b-versatile",
        timeout_ms: int = DEFAULT_TIMEOUT_MS,
    ) -> None:
        super().__init__(
            api_key=api_key,
            base_url="https://api.groq.com/openai/v1",
            model=model,
            provider_name="Groq",
            timeout_ms=timeout_ms,
        )


class LLM:
    """Unified LLM client returning structured JSON-serializable dicts.

    Wraps Gemini, OpenAI, or Groq providers with automatic retries, exponential
    backoff with jitter, OpenTelemetry spans, and Prometheus metrics.
    """

    def __init__(
        self,
        api_key: str = "",
        model: str = "",
        strong_model: str | None = None,
        timeout_ms: int = DEFAULT_TIMEOUT_MS,
        max_retries: int = MAX_RETRIES,
        provider: str = "gemini",
        provider_instance: BaseLLMProvider | None = None,
    ) -> None:
        self.api_key = api_key
        self.model = model
        self.strong_model = strong_model or model
        self.timeout_ms = timeout_ms
        self.max_retries = max_retries
        self.provider_name = (provider or "gemini").lower()
        self.last_usage: Any | None = None

        if provider_instance is not None:
            self.provider = provider_instance
        elif self.provider_name == "openai":
            self.provider = OpenAIProvider(api_key, model=model, timeout_ms=timeout_ms)
        elif self.provider_name == "groq":
            self.provider = GroqProvider(api_key, model=model, timeout_ms=timeout_ms)
        else:
            self.provider = GeminiProvider(api_key, model=model, timeout_ms=timeout_ms)

    @classmethod
    def create_from_settings(cls, settings: Any) -> "LLM":
        """Instantiate an LLM facade matching active configuration and available keys."""
        active_provider = getattr(settings, "active_llm_provider", "gemini").lower()
        if active_provider == "openai":
            return cls(
                api_key=getattr(settings, "openai_api_key", ""),
                model=getattr(settings, "openai_model", "gpt-4o"),
                strong_model=getattr(settings, "openai_model_strong", "gpt-4o"),
                timeout_ms=getattr(settings, "agent_timeout_s", 240) * 1000,
                provider="openai",
            )
        if active_provider == "groq":
            return cls(
                api_key=getattr(settings, "groq_api_key", ""),
                model=getattr(settings, "groq_model", "llama-3.3-70b-versatile"),
                strong_model=getattr(settings, "groq_model_strong", "llama-3.3-70b-versatile"),
                timeout_ms=getattr(settings, "agent_timeout_s", 240) * 1000,
                provider="groq",
            )
        return cls(
            api_key=getattr(settings, "gemini_api_key", ""),
            model=getattr(settings, "gemini_model", "gemini-2.5-flash"),
            strong_model=getattr(settings, "gemini_model_strong", "gemini-2.5-pro"),
            timeout_ms=getattr(settings, "agent_timeout_s", 240) * 1000,
            provider="gemini",
        )

    def model_for(self, tier: str | None) -> str:
        """Resolve a model tier ("default" | "strong") to a concrete model."""
        if tier == "strong":
            return self.strong_model
        return self.model

    @staticmethod
    def _parse_json(text: str) -> dict[str, Any]:
        """Backward-compatible static parser method."""
        return parse_json_object(text)

    def json(
        self,
        prompt: str,
        schema: type | dict[str, Any] | None = None,
        model: str | None = None,
    ) -> dict[str, Any]:
        """Return a JSON dict for ``prompt``, retrying transient failures."""
        from app.metrics import LLM_CALLS, LLM_COST, LLM_TOKENS
        from app.otel import span_error, start_span

        target_model = model or self.model
        span = start_span(
            "llm.json",
            model=target_model,
            provider=self.provider_name,
            input_chars=len(prompt),
        )
        last_error: Exception | None = None

        try:
            for attempt in range(self.max_retries):
                try:
                    result = self._generate_once(prompt, schema, target_model)
                    usage = getattr(self, "last_usage", None)
                    if usage is not None:
                        input_tokens = int(getattr(usage, "prompt_token_count", 0) or 0)
                        output_tokens = int(getattr(usage, "candidates_token_count", 0) or 0)
                        span.set_attribute("input_tokens", input_tokens)
                        span.set_attribute("output_tokens", output_tokens)
                        LLM_TOKENS.labels(type="input").inc(input_tokens)
                        LLM_TOKENS.labels(type="output").inc(output_tokens)
                        LLM_COST.inc(
                            cost_usd(
                                input_tokens,
                                output_tokens,
                                provider=self.provider_name,
                                model=target_model,
                            )
                        )
                    return result
                except LLMError as exc:
                    LLM_CALLS.labels(model=target_model).inc()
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
        except Exception as exc:  # noqa: BLE001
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
        target_model = model or self.model
        parsed, in_tok, out_tok = self.provider.generate(prompt, schema, target_model)
        self.last_usage = SimpleNamespace(prompt_token_count=in_tok, candidates_token_count=out_tok)
        return parsed
