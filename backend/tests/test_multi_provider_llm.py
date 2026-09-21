import json
from unittest.mock import MagicMock

import pytest

from app.config import Settings
from app.pipeline.llm import (
    LLM,
    BaseLLMProvider,
    GeminiProvider,
    GroqProvider,
    LLMError,
    OpenAIProvider,
    cost_usd,
)


def test_cost_usd_multi_provider():
    # Gemini Flash list pricing: $0.30/M in, $2.50/M out
    assert cost_usd(
        1_000_000, 0, provider="gemini", model="gemini-2.5-flash"
    ) == pytest.approx(0.30)
    assert cost_usd(
        0, 1_000_000, provider="gemini", model="gemini-2.5-flash"
    ) == pytest.approx(2.50)

    # OpenAI GPT-4o: $2.50/M in, $10.00/M out
    assert cost_usd(1_000_000, 0, provider="openai", model="gpt-4o") == pytest.approx(2.50)
    assert cost_usd(0, 1_000_000, provider="openai", model="gpt-4o") == pytest.approx(10.00)

    # Groq Llama 3.3 70B: $0.59/M in, $0.79/M out
    assert cost_usd(
        1_000_000, 0, provider="groq", model="llama-3.3-70b-versatile"
    ) == pytest.approx(0.59)
    assert cost_usd(
        0, 1_000_000, provider="groq", model="llama-3.3-70b-versatile"
    ) == pytest.approx(0.79)


def test_openai_provider_generation(monkeypatch):
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "choices": [
            {"message": {"content": json.dumps({"topic": "AI", "score": 95})}}
        ],
        "usage": {
            "prompt_tokens": 120,
            "completion_tokens": 45,
        },
    }

    mock_client = MagicMock()
    mock_client.post.return_value = mock_resp
    mock_client.__enter__.return_value = mock_client
    mock_client.__exit__.return_value = None

    monkeypatch.setattr("httpx.Client", lambda **kwargs: mock_client)

    provider = OpenAIProvider(api_key="sk-test", model="gpt-4o")
    result, in_tok, out_tok = provider.generate("hello", schema=None, model="gpt-4o")

    assert result == {"topic": "AI", "score": 95}
    assert in_tok == 120
    assert out_tok == 45
    assert mock_client.post.called
    call_args = mock_client.post.call_args
    assert "api.openai.com" in call_args[0][0]
    assert call_args[1]["headers"]["Authorization"] == "Bearer sk-test"


def test_groq_provider_generation(monkeypatch):
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "choices": [
            {"message": {"content": "```json\n{\"summary\": \"fast inference\"}\n```"}}
        ],
        "usage": {
            "prompt_tokens": 80,
            "completion_tokens": 30,
        },
    }

    mock_client = MagicMock()
    mock_client.post.return_value = mock_resp
    mock_client.__enter__.return_value = mock_client
    mock_client.__exit__.return_value = None

    monkeypatch.setattr("httpx.Client", lambda **kwargs: mock_client)

    provider = GroqProvider(api_key="gsk-test", model="llama-3.3-70b-versatile")
    result, in_tok, out_tok = provider.generate(
        "hello", schema=None, model="llama-3.3-70b-versatile"
    )

    assert result == {"summary": "fast inference"}
    assert in_tok == 80
    assert out_tok == 30
    assert "api.groq.com" in mock_client.post.call_args[0][0]


def test_openai_provider_http_error(monkeypatch):
    mock_resp = MagicMock()
    mock_resp.status_code = 401
    mock_resp.text = "Unauthorized"

    mock_client = MagicMock()
    mock_client.post.return_value = mock_resp
    mock_client.__enter__.return_value = mock_client
    mock_client.__exit__.return_value = None

    monkeypatch.setattr("httpx.Client", lambda **kwargs: mock_client)

    provider = OpenAIProvider(api_key="bad-key", model="gpt-4o")
    with pytest.raises(LLMError, match="OpenAI API error 401"):
        provider.generate("test", schema=None, model="gpt-4o")


def test_llm_create_from_settings_auto_detection():
    # 1. Gemini key present -> gemini
    s1 = Settings(gemini_api_key="gem-key", openai_api_key="", groq_api_key="")
    llm1 = LLM.create_from_settings(s1)
    assert isinstance(llm1.provider, GeminiProvider)
    assert llm1.provider_name == "gemini"

    # 2. Only OpenAI key present -> openai
    s2 = Settings(gemini_api_key="", openai_api_key="sk-test", groq_api_key="")
    llm2 = LLM.create_from_settings(s2)
    assert isinstance(llm2.provider, OpenAIProvider)
    assert llm2.provider_name == "openai"

    # 3. Only Groq key present -> groq
    s3 = Settings(gemini_api_key="", openai_api_key="", groq_api_key="gsk-test")
    llm3 = LLM.create_from_settings(s3)
    assert isinstance(llm3.provider, GroqProvider)
    assert llm3.provider_name == "groq"

    # 4. Explicit override llm_provider="groq" even with gemini key
    s4 = Settings(llm_provider="groq", gemini_api_key="gem-key", groq_api_key="gsk-test")
    llm4 = LLM.create_from_settings(s4)
    assert isinstance(llm4.provider, GroqProvider)
    assert llm4.provider_name == "groq"


def test_llm_facade_retry_with_openai(monkeypatch):
    monkeypatch.setattr("app.pipeline.llm.time.sleep", lambda _: None)
    calls = {"count": 0}

    class MockFailingProvider(BaseLLMProvider):
        def generate(self, prompt, schema=None, model=None):
            calls["count"] += 1
            if calls["count"] == 1:
                raise LLMError("temporary rate limit")
            return ({"success": True}, 50, 25)

    provider = MockFailingProvider()
    llm = LLM(model="gpt-4o", provider="openai", provider_instance=provider, max_retries=3)
    out = llm.json("test prompt")
    assert out == {"success": True}
    assert calls["count"] == 2
