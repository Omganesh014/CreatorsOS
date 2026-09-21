import time

from conftest import make_project

from app.db import get_sessionmaker
from app.models import AgentResult, Run
from app.pipeline.base import validate_output
from app.pipeline.registry import AGENT_ORDER, get_agent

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
        if detail.get("status") in ("completed", "failed", "cancelled"):
            return detail
        time.sleep(0.05)
    raise AssertionError(f"run {run_id} did not reach a terminal state in time")


def _mock_outputs_until(name: str) -> list[dict]:
    """Replay the mock pipeline up to (excluding) ``name`` and return results."""
    context: dict = {}
    outputs = []
    for agent_name in AGENT_ORDER:
        if agent_name == name:
            break
        output = validate_output(agent_name, get_agent(agent_name).mock(VALID_CONFIG, context))
        context[agent_name] = output
        outputs.append({"agent": agent_name, "output": output})
    return outputs


def test_idempotency_key_returns_same_run(client, auth_headers):
    project = make_project(client, auth_headers)
    headers = {"Idempotency-Key": "create-video-1", **auth_headers}
    first = client.post(f"/projects/{project['id']}/runs", headers=headers)
    second = client.post(f"/projects/{project['id']}/runs", headers=headers)
    assert first.status_code == 201
    assert second.status_code == 201  # response_model + status_code path
    assert first.json()["id"] == second.json()["id"]
    # different key -> a new run
    other = client.post(
        f"/projects/{project['id']}/runs",
        headers={"Idempotency-Key": "x2", **auth_headers},
    )
    assert other.json()["id"] != first.json()["id"]


def test_rerun_creates_child_version(client, auth_headers):
    project = make_project(client, auth_headers)
    run = client.post(f"/projects/{project['id']}/runs", headers=auth_headers).json()
    _wait_for_terminal(client, run["id"], headers=auth_headers)

    child = client.post(f"/runs/{run['id']}/rerun", headers=auth_headers).json()
    assert child["parent_run_id"] == run["id"]
    assert child["version"] == run["version"] + 1
    _wait_for_terminal(client, child["id"], headers=auth_headers)
    detail = client.get(f"/runs/{child['id']}", headers=auth_headers).json()
    assert detail["status"] == "completed"
    assert len(detail["results"]) == len(AGENT_ORDER)


def test_retry_agent_resumes_from_failed_agent(client, auth_headers):
    project = make_project(client, auth_headers)

    # Seed a failed run directly: completed results up to 'voice', failed at 'video'.
    from datetime import UTC, datetime, timedelta

    now = datetime.now(UTC)
    with get_sessionmaker()() as db:
        run = Run(project_id=project["id"], status="failed", error="boom")
        db.add(run)
        db.flush()
        for index, result in enumerate(_mock_outputs_until("video")):
            db.add(
                AgentResult(
                    run_id=run.id,
                    agent=result["agent"],
                    status="completed",
                    contract_version=1,
                    output=result["output"],
                    created_at=now - timedelta(seconds=30 - index),
                )
            )
        db.add(
            AgentResult(
                run_id=run.id,
                agent="video",
                status="failed",
                contract_version=1,
                error="boom",
                created_at=now,
            )
        )
        db.commit()
        run_id = run.id

    retried = client.post(f"/runs/{run_id}/agents/video/retry", headers=auth_headers)
    assert retried.status_code == 200, retried.text
    assert retried.json()["status"] == "pending"

    detail = _wait_for_terminal(client, run_id, headers=auth_headers)
    assert detail["status"] == "completed"
    agents = [r["agent"] for r in detail["results"]]
    assert agents == AGENT_ORDER
    assert all(r["status"] == "completed" for r in detail["results"])
    assert all(r["agent"] != "video" or r["output"] for r in detail["results"])


def test_retry_unknown_agent_rejected(client, auth_headers):
    project = make_project(client, auth_headers)
    run = client.post(f"/projects/{project['id']}/runs", headers=auth_headers).json()
    _wait_for_terminal(client, run["id"], headers=auth_headers)
    response = client.post(
        f"/runs/{run['id']}/agents/doesnotexist/retry", headers=auth_headers
    )
    assert response.status_code == 422


def test_retry_completed_run_regenerates_the_requested_stage(client, auth_headers):
    project = make_project(client, auth_headers)
    run = client.post(f"/projects/{project['id']}/runs", headers=auth_headers).json()
    _wait_for_terminal(client, run["id"], headers=auth_headers)
    response = client.post(f"/runs/{run['id']}/agents/trend/retry", headers=auth_headers)
    assert response.status_code == 200
    assert response.json()["status"] in ("pending", "running", "completed")


def test_cancel_pending_run(client, auth_headers):
    project = make_project(client, auth_headers)
    with get_sessionmaker()() as db:
        run = Run(project_id=project["id"], status="pending")
        db.add(run)
        db.commit()
        run_id = run.id

    response = client.post(f"/runs/{run_id}/cancel", headers=auth_headers)
    assert response.status_code == 200
    assert response.json()["status"] == "cancelled"
    # cancelling again is idempotent
    assert (
        client.post(f"/runs/{run_id}/cancel", headers=auth_headers).json()["status"]
        == "cancelled"
    )


def test_cancel_pending_run_persists(client, auth_headers):
    """Regression: cancelling a pending run must COMMIT, not just mutate the
    in-memory ORM object. A fresh read (new session) — which is what the queued
    worker also does — must see 'cancelled', otherwise the run executes anyway."""
    project = make_project(client, auth_headers)
    with get_sessionmaker()() as db:
        run = Run(project_id=project["id"], status="pending")
        db.add(run)
        db.commit()
        run_id = run.id

    assert client.post(f"/runs/{run_id}/cancel", headers=auth_headers).status_code == 200

    # Fresh HTTP read hits the DB via a new session.
    assert client.get(f"/runs/{run_id}", headers=auth_headers).json()["status"] == "cancelled"
    # And the persisted row itself is cancelled (what the worker sees).
    with get_sessionmaker()() as db:
        assert db.get(Run, run_id).status == "cancelled"


def test_worker_builds():
    from worker import build_worker

    worker = build_worker()
    assert worker is not None
