"""Content-policy gate: a rejected quality review blocks the upload agent."""

import time

from conftest import make_project

from app.pipeline.agents.quality import QualityAgent

DISAPPROVING = {
    "dimensions": [
        {"name": "Accuracy", "score": 45},
        {"name": "Research quality", "score": 30},
        {"name": "Hook", "score": 20},
        {"name": "Retention potential", "score": 15},
        {"name": "Originality", "score": 40},
        {"name": "SEO", "score": 25},
        {"name": "Policy safety", "score": 60},
        {"name": "Citation quality", "score": 10},
        {"name": "Thumbnail appeal", "score": 50},
    ],
    "score": 3,
    "decision": "regenerate",
    "issues": ["unsafe claim"],
    "fixes": ["remove the claim"],
    "approved": False,
}


def _wait_for_terminal(client, run_id: str, timeout: float = 10.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        detail = client.get(f"/runs/{run_id}").json()
        if detail["status"] in ("completed", "failed", "cancelled"):
            return detail
        time.sleep(0.05)
    raise AssertionError(f"run {run_id} did not reach a terminal state in time")


def test_content_policy_blocks_upload(client, auth_headers, monkeypatch):
    monkeypatch.setattr(
        QualityAgent, "mock", lambda self, config, context: dict(DISAPPROVING)
    )

    project = make_project(client, auth_headers)
    run = client.post(f"/projects/{project['id']}/runs", headers=auth_headers).json()
    detail = _wait_for_terminal(client, run["id"])

    assert detail["status"] == "failed"
    assert "quality" in detail["error"]
    results = {r["agent"]: r for r in detail["results"]}
    assert results["quality"]["status"] == "completed"
    assert results["upload"]["status"] == "failed"
    assert "quality approval" in results["upload"]["error"]
    assert all(
        r["status"] == "completed"
        for r in detail["results"]
        if r["agent"] != "upload"
    )
