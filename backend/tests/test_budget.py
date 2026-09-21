"""Cost budget enforcement: a run that exceeds COST_BUDGET_USD stops failed."""

import time

from conftest import make_project


def _wait_for_terminal(client, run_id: str, headers: dict | None = None) -> dict:
    start = time.monotonic()
    while time.monotonic() - start < 10:
        detail = client.get(f"/runs/{run_id}", headers=headers or {}).json()
        if detail.get("status") in ("completed", "failed", "cancelled"):
            return detail
        time.sleep(0.05)
    raise AssertionError(f"run {run_id} did not reach a terminal state in time")


def test_run_exceeding_budget_fails(client, auth_headers, monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "cost_budget_usd", 0.5)
    # Every completed agent records a fixed cost regardless of mock tokens.
    monkeypatch.setattr("app.pipeline.orchestrator.cost_usd", lambda i, o: 0.4)

    project = make_project(client, auth_headers)
    run = client.post(f"/projects/{project['id']}/runs", headers=auth_headers).json()
    detail = _wait_for_terminal(client, run["id"], auth_headers)

    assert detail["status"] == "failed"
    assert "cost budget exceeded" in detail["error"]
    # Two agents cost 0.8 > 0.5; everything downstream never ran.
    completed = [r for r in detail["results"] if r["status"] == "completed"]
    assert len(completed) <= 2
    assert "trend" in [r["agent"] for r in completed]


def test_run_within_budget_completes(client, auth_headers, monkeypatch):
    from app.config import get_settings

    # 14 agents x $0.40 = $5.60; budget must sit above that.
    monkeypatch.setattr(get_settings(), "cost_budget_usd", 6.0)
    monkeypatch.setattr("app.pipeline.orchestrator.cost_usd", lambda i, o: 0.4)

    project = make_project(client, auth_headers)
    run = client.post(f"/projects/{project['id']}/runs", headers=auth_headers).json()
    detail = _wait_for_terminal(client, run["id"], auth_headers)

    assert detail["status"] == "completed"
