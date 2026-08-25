"""Regression test for the real-mode LLM-injection bug.

``registry.get_agent()`` returns agents with ``llm=None``. The orchestrator
builds a single ``LLM`` per run and MUST assign ``agent.llm = llm`` before
invoking each stage; otherwise every LLM-backed agent enters ``base.real()``
with ``self.llm is None`` and raises "has no LLM client in real mode" — i.e.
real mode dies at the very first agent (``trend``).

This test forces real mode with a fake ``LLM`` (no network) and a spy agent
that records the ``llm`` it was handed at ``real()`` time. Without the
``agent.llm = llm`` line the recorded value is ``None`` and the assertion fails.
"""

from datetime import UTC, datetime

from conftest import make_project

import app.pipeline.orchestrator as orch
from app.db import get_sessionmaker
from app.models import Run
from app.pipeline.base import AgentContractError

VALID_CONFIG = {
    "name": "Test project",
    "niche": "AI tools for creators",
    "length_minutes": 1,
    "style": "educational",
    "audience": "beginner creators",
    "language": "English",
    "upload_time": "18:00",
}


class _FakeLLM:
    """Stand-in for ``app.pipeline.llm.LLM`` — constructed by the orchestrator
    in real mode. No network; just enough surface for the loop to touch."""

    def __init__(self, *args, **kwargs):
        self.last_usage = None

    def model_for(self, tier):
        return "fake-model"


class _SpyAgent:
    """Replaces the real ``trend`` agent. Captures the injected ``llm`` when
    ``real()`` runs, then raises to stop the pipeline immediately."""

    name = "trend"
    contract_version = 1
    prompt_version = 1
    model_tier = "flash"

    def __init__(self, captured):
        self._captured = captured
        self.llm = None  # pre-fix default: orchestrator must overwrite this
        self.run_id = None
        self.media_dir = None
        self.on_progress = None

    def window_context(self, context):
        return {}

    def real(self, config, context):
        self._captured.append(self.llm)
        raise AgentContractError("SPY_STOP")

    def mock(self, config, context):  # pragma: no cover - real() is selected
        raise AssertionError("mock() should not run in real mode")


def _seed_run(project_id: str) -> str:
    with get_sessionmaker()() as db:
        run = Run(project_id=project_id, status="queued", created_at=datetime.now(UTC))
        db.add(run)
        db.commit()
        return run.id


def test_orchestrator_injects_llm_into_agents(client, auth_headers, monkeypatch):
    project = make_project(client, auth_headers)
    run_id = _seed_run(project["id"])

    captured: list = []
    fake_llm_holder: dict = {}

    def _fake_llm_factory(*args, **kwargs):
        llm = _FakeLLM(*args, **kwargs)
        fake_llm_holder["llm"] = llm
        return llm

    # Force real mode (bypass the key/MOCK_MODE gate) and construct our fake LLM.
    settings = orch.get_settings()
    monkeypatch.setattr(type(settings), "mock", property(lambda self: False))
    monkeypatch.setattr("app.pipeline.llm.LLM", _fake_llm_factory)
    # Neutralise the result cache so the spy's real() is always invoked.
    monkeypatch.setattr(orch, "cache_get", lambda *a, **k: None)

    # Swap the first agent for a spy; other stages are never reached.
    original_get_agent = orch.get_agent

    def _spy_get_agent(name):
        if name == "trend":
            return _SpyAgent(captured)
        return original_get_agent(name)

    monkeypatch.setattr(orch, "get_agent", _spy_get_agent)

    # The spy raises AgentContractError -> orchestrator wraps it as
    # RunPipelineError. We only care that the agent was handed a live LLM.
    try:
        orch.run_pipeline(run_id, VALID_CONFIG)
    except orch.RunPipelineError:
        pass

    assert captured, "trend agent's real() was never invoked"
    assert captured[0] is not None, "orchestrator failed to inject agent.llm (real mode broken)"
    assert captured[0] is fake_llm_holder["llm"], "injected llm is not the run's LLM instance"
