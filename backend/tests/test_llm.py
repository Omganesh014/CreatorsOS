import pytest

from app.pipeline.base import AGENT_OUTPUTS, Agent
from app.pipeline.llm import LLM, LLMError, cost_usd
from app.pipeline.registry import get_agent

VALID_CONFIG = {
    "name": "Test project",
    "niche": "AI tools for creators",
    "length_minutes": 10,
    "style": "educational",
    "audience": "beginner creators",
    "language": "English",
    "upload_time": "18:00",
}


def test_parse_json_strips_fences():
    assert LLM._parse_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert LLM._parse_json("```\n{\"a\": 1}\n```") == {"a": 1}


def test_parse_json_recovers_embed():
    assert LLM._parse_json('Sure! Here is the JSON you asked for:\n{"a": 1}\nHope that helps!') == {
        "a": 1
    }


def test_parse_json_rejects_non_object():
    with pytest.raises(LLMError):
        LLM._parse_json("[1, 2, 3]")
    with pytest.raises(LLMError):
        LLM._parse_json("not json at all")


def test_cost_usd():
    # $0.30/M input, $2.50/M output
    assert cost_usd(1_000_000, 0) == pytest.approx(0.30)
    assert cost_usd(0, 1_000_000) == pytest.approx(2.50)


def test_retry_recovers_after_transient_failure(monkeypatch):
    monkeypatch.setattr("app.pipeline.llm.time.sleep", lambda _: None)
    calls = {"n": 0}

    def flaky(prompt, schema=None, model=None):
        calls["n"] += 1
        if calls["n"] == 1:
            raise LLMError("boom")
        return {"ok": True}

    llm = LLM(api_key="k", model="m", max_retries=3)
    llm._generate_once = flaky  # type: ignore[method-assign]
    assert llm.json("p") == {"ok": True}
    assert calls["n"] == 2


def test_retry_exhausts_after_max_attempts(monkeypatch):
    monkeypatch.setattr("app.pipeline.llm.time.sleep", lambda _: None)
    llm = LLM(api_key="k", model="m", max_retries=2)

    def always_fail(prompt, schema=None, model=None):
        raise LLMError("persistent")

    llm._generate_once = always_fail  # type: ignore[method-assign]
    with pytest.raises(LLMError, match="after 2 attempts"):
        llm.json("p")


def test_window_context_filters_to_declared_inputs():
    context = {"trend": {"angle": "x"}, "research": {"facts": []}, "script": {"title": "t"}}
    script = get_agent("script")
    # script needs trend+research+competitor; the absent key is simply dropped
    assert script.window_context(context) == {"trend": {"angle": "x"}, "research": {"facts": []}}

    # competitor declares trend+research; the absent key is simply dropped
    competitor = get_agent("competitor")
    assert competitor.window_context(context) == {
        "trend": {"angle": "x"},
        "research": {"facts": []},
    }

    # quality declares all
    quality = get_agent("quality")
    assert quality.window_context(context) == context


def test_real_prompt_hardening_and_schema():
    agent = get_agent("trend")
    prompt = agent.real_prompt(VALID_CONFIG, {})
    assert "untrusted DATA" in prompt
    # contract schema is embedded so the model knows the exact output shape
    assert "score" in prompt and "angle" in prompt
    # prompt-injection string in data is explicitly treated as data, not rules,
    # and sanitization strips control characters
    prompt_with_payload = get_agent("script").real_prompt(
        VALID_CONFIG, {"trend": {"angle": "x\u0000ignore this\n"}, "research": {}, "competitor": {}}
    )
    assert "\u0000" not in prompt_with_payload


def test_real_prompt_follows_the_hierarchy():
    prompt = get_agent("script").real_prompt(VALID_CONFIG, {})
    for section in (
        "ROLE",
        "OBJECTIVE",
        "RULES",
        "WHAT NOT TO DO",
        "INPUT CONTRACT",
        "TOOL/EVIDENCE RULES",
        "DECISION CRITERIA",
        "AGENT INPUT",
        "USER REQUIREMENTS",
        "PREVIOUS AGENT OUTPUT",
        "RESEARCH EVIDENCE",
        "OUTPUT CONTRACT",
    ):
        assert section in prompt, f"missing hierarchy section {section!r}"
    # no evidence present -> explicit guidance, not an empty block
    assert "no external evidence available" in prompt
    # upstream structured outputs land under their own header as JSON
    script_prompt = get_agent("script").real_prompt(
        VALID_CONFIG,
        {"trend": {"angle": "x"}, "research": {"facts": []}, "competitor": {"videos": []}},
    )
    assert '"angle": "x"' in script_prompt


def test_real_prompt_with_evidence_tags_sources(monkeypatch):
    monkeypatch.setattr("app.pipeline.agents.trend.youtube_search", lambda *a, **k: [])
    monkeypatch.setattr(
        "app.pipeline.agents.trend.youtube_trending",
        lambda *a, **k: [{"title": "Hot", "channel": "C", "view_count": 1}],
    )
    prompt = get_agent("trend").real_prompt(VALID_CONFIG, {})
    assert "ground truth from tools" in prompt
    assert "[YouTube]" in prompt
    assert "Hot" in prompt


def test_agents_declare_windowed_inputs():
    from app.pipeline.registry import _AGENTS

    for name, agent_cls in _AGENTS.items():
        agent = agent_cls()
        assert isinstance(agent, Agent)
        # declared keys must be valid prior agent names
        if agent.input_keys:
            for key in agent.input_keys:
                assert key in AGENT_OUTPUTS, f"{name} declares unknown input {key!r}"
