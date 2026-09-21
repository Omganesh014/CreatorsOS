import time

from conftest import make_project

from app.db import get_sessionmaker
from app.models import AgentResult, Run
from app.pipeline.base import AgentContractError, validate_output
from app.pipeline.orchestrator import run_pipeline
from app.pipeline.registry import AGENT_ORDER, get_agent

EXPECTED_ORDER = [
    "trend",
    "planner",
    "research",
    "competitor",
    "script",
    "seo",
    "voice",
    "video",
    "tts",
    "footage",
    "render",
    "thumbnail",
    "quality",
    "upload",
]

VALID_CONFIG = {
    "name": "Test project",
    "niche": "AI tools for creators",
    "length_minutes": 10,
    "style": "educational",
    "audience": "beginner creators",
    "language": "English",
    "upload_time": "18:00",
}


def _wait_for_terminal(
    client, run_id: str, timeout: float = 10.0, headers: dict | None = None
) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        detail = client.get(f"/runs/{run_id}", headers=headers or {}).json()
        if detail.get("status") in ("completed", "failed"):
            return detail
        time.sleep(0.05)
    raise AssertionError(f"run {run_id} did not reach a terminal state in time")


def test_agent_order_matches_contracts():
    assert AGENT_ORDER == EXPECTED_ORDER


def test_agent_registry_instantiates_and_mocks_every_stage():
    config = VALID_CONFIG
    context: dict = {}
    for name in AGENT_ORDER:
        agent = get_agent(name)
        assert agent.name == name
        agent.run_id = "registry-test"
        agent.media_dir = "media"
        output = validate_output(name, agent.mock(config, context))
        context[name] = output
    assert context["upload"]["visibility"] == "private"


def test_validate_output_rejects_bad_shape():
    try:
        validate_output("trend", {"trends": [], "angle": 123, "score": "high"})
    except AgentContractError:
        pass
    else:
        raise AssertionError("expected AgentContractError for malformed trend output")


def test_validate_output_rejects_unknown_agent():
    try:
        validate_output("nope", {})
    except AgentContractError:
        pass
    else:
        raise AssertionError("expected AgentContractError for unknown agent")


def test_mock_pipeline_runs_end_to_end(client, auth_headers):
    project = make_project(client, auth_headers)
    run = client.post(f"/projects/{project['id']}/runs", headers=auth_headers).json()
    detail = _wait_for_terminal(client, run["id"], headers=auth_headers)

    assert detail["status"] == "completed"
    agents = [result["agent"] for result in detail["results"]]
    assert agents == EXPECTED_ORDER
    assert all(result["status"] == "completed" for result in detail["results"])
    upload = detail["results"][-1]["output"]
    assert upload["scheduled_time"] == "18:00"
    assert upload["video_url"] is None


def test_project_and_run_links(client, auth_headers):
    project = make_project(client, auth_headers)
    run = client.post(f"/projects/{project['id']}/runs", headers=auth_headers).json()
    detail = client.get(f"/projects/{project['id']}", headers=auth_headers).json()
    assert any(r["id"] == run["id"] for r in detail["runs"])


def test_run_requires_project(client, auth_headers):
    assert client.post("/projects/missing/runs", headers=auth_headers).status_code == 404


def test_project_validation(client, auth_headers):
    response = client.post("/projects", json={"name": "x"}, headers=auth_headers)
    assert response.status_code == 422


def test_sse_serves_terminal_run_events(client, auth_headers):
    project = make_project(client, auth_headers)
    run = client.post(f"/projects/{project['id']}/runs", headers=auth_headers).json()
    _wait_for_terminal(client, run["id"], headers=auth_headers)

    with client.stream("GET", f"/runs/{run['id']}/events", headers=auth_headers) as response:
        assert response.status_code == 200
        assert "text/event-stream" in response.headers["content-type"]
        body = "".join(response.iter_text())
        assert 'run_completed' in body
        assert 'agent_completed' in body
        assert body.count("data: ") >= 11


def _seed_run_failed_at(project_id: str, fail_stage: str, *, trend_angle: str | None = None) -> str:
    """Seed a run that completed every stage before ``fail_stage`` and failed
    there (mirrors what the orchestrator persists on a mid-pipeline failure)."""
    from datetime import UTC, datetime, timedelta

    now = datetime.now(UTC)
    context: dict = {}
    with get_sessionmaker()() as db:
        run = Run(project_id=project_id, status="failed", error="boom")
        db.add(run)
        db.flush()
        index = 0
        for agent_name in AGENT_ORDER:
            if agent_name == fail_stage:
                break
            output = validate_output(agent_name, get_agent(agent_name).mock(VALID_CONFIG, context))
            if agent_name == "trend" and trend_angle is not None:
                output["angle"] = trend_angle
                output = validate_output("trend", output)
            context[agent_name] = output
            db.add(
                AgentResult(
                    run_id=run.id,
                    agent=agent_name,
                    status="completed",
                    contract_version=1,
                    output=output,
                    created_at=now - timedelta(seconds=60 - index),
                )
            )
            index += 1
        db.add(
            AgentResult(
                run_id=run.id,
                agent=fail_stage,
                status="failed",
                contract_version=1,
                error="boom",
                created_at=now - timedelta(seconds=60 - index),
            )
        )
        db.commit()
        return run.id


def test_queue_resume_skips_completed_stages(client, auth_headers):
    """Regression: automatic queue resume (resume_from=None) must restart at the
    first NON-completed stage, not re-run already-completed stages. Previously
    start_index=min(done) re-ran everything from the earliest completed stage."""
    project = make_project(client, auth_headers)
    run_id = _seed_run_failed_at(project["id"], "video", trend_angle="SENTINEL_ANGLE")

    # Simulate the queue re-invoking the pipeline after the earlier failure.
    run_pipeline(run_id, VALID_CONFIG)

    detail = client.get(f"/runs/{run_id}", headers=auth_headers).json()
    assert detail["status"] == "completed"
    agents = [r["agent"] for r in detail["results"]]
    assert agents == AGENT_ORDER  # exactly one authoritative row per agent
    assert all(r["status"] == "completed" for r in detail["results"])

    # 'trend' completed before the failure: its sentinel output must survive,
    # proving the stage was skipped (seeded context reused), not regenerated.
    trend = next(r for r in detail["results"] if r["agent"] == "trend")
    assert trend["output"]["angle"] == "SENTINEL_ANGLE"

    # And it was not re-executed: still exactly one trend row in the DB.
    with get_sessionmaker()() as db:
        trend_rows = (
            db.query(AgentResult)
            .filter(AgentResult.run_id == run_id, AgentResult.agent == "trend")
            .count()
        )
    assert trend_rows == 1
