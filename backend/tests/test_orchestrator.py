import time

from conftest import make_project

from app.pipeline.base import AgentContractError, validate_output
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


def _wait_for_terminal(client, run_id: str, timeout: float = 10.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        detail = client.get(f"/runs/{run_id}").json()
        if detail["status"] in ("completed", "failed"):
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
    detail = _wait_for_terminal(client, run["id"])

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
    detail = client.get(f"/projects/{project['id']}").json()
    assert any(r["id"] == run["id"] for r in detail["runs"])


def test_run_requires_project(client, auth_headers):
    assert client.post("/projects/missing/runs", headers=auth_headers).status_code == 404


def test_project_validation(client, auth_headers):
    response = client.post("/projects", json={"name": "x"}, headers=auth_headers)
    assert response.status_code == 422


def test_sse_serves_terminal_run_events(client, auth_headers):
    project = make_project(client, auth_headers)
    run = client.post(f"/projects/{project['id']}/runs", headers=auth_headers).json()
    _wait_for_terminal(client, run["id"])

    with client.stream("GET", f"/runs/{run['id']}/events") as response:
        assert response.status_code == 200
        assert "text/event-stream" in response.headers["content-type"]
        body = "".join(response.iter_text())
        assert 'run_completed' in body
        assert 'agent_completed' in body
        assert body.count("data: ") >= 11
