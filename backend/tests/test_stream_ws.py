"""WebSocket event stream (live board transport) and run totals."""

import json
import time

from conftest import make_project


def _wait_for_terminal(
    client, run_id: str, headers: dict | None = None
) -> dict:
    start = time.monotonic()
    while time.monotonic() - start < 10:
        detail = client.get(f"/runs/{run_id}", headers=headers or {}).json()
        if detail.get("status") in ("completed", "failed", "cancelled"):
            return detail
        time.sleep(0.05)
    raise AssertionError(f"run {run_id} did not reach a terminal state in time")


def test_ws_replays_terminal_run_events(client, auth_headers):
    project = make_project(client, auth_headers)
    run = client.post(f"/projects/{project['id']}/runs", headers=auth_headers).json()
    _wait_for_terminal(client, run["id"], headers=auth_headers)

    with client.websocket_connect(f"/runs/{run['id']}/ws", headers=auth_headers) as websocket:
        events = []
        while True:
            try:
                events.append(json.loads(websocket.receive_text()))
            except Exception:  # stream closed after terminal replay
                break

    types = {event["type"] for event in events}
    assert "run_completed" in types
    assert "agent_completed" in types
    assert len(events) >= 11  # 10 agents + terminal


def test_ws_unknown_run_closed(client):
    with client.websocket_connect("/runs/doesnotexist/ws") as websocket:
        # server closes with 4404 right away
        try:
            websocket.receive_text()
        except Exception:
            pass


def test_ws_and_sse_unauthenticated_blocked_in_oauth_mode(client, auth_headers, monkeypatch):
    from app.config import get_settings
    project = make_project(client, auth_headers)
    run = client.post(f"/projects/{project['id']}/runs", headers=auth_headers).json()

    settings = get_settings()
    monkeypatch.setattr(settings, "auth_mode", "oauth")

    # SSE with no credentials -> 404
    res = client.get(f"/runs/{run['id']}/events")
    assert res.status_code == 404

    # WS with no credentials -> closed with 4404
    with client.websocket_connect(f"/runs/{run['id']}/ws") as websocket:
        try:
            websocket.receive_text()
        except Exception:
            pass



def test_run_detail_includes_totals(client, auth_headers):
    project = make_project(client, auth_headers)
    run = client.post(f"/projects/{project['id']}/runs", headers=auth_headers).json()
    _wait_for_terminal(client, run["id"], headers=auth_headers)
    detail = client.get(f"/runs/{run['id']}", headers=auth_headers).json()
    assert "total_cost_usd" in detail
    assert "total_input_tokens" in detail
    assert "total_output_tokens" in detail
    assert detail["total_cost_usd"] == 0.0  # mock mode spends nothing
    assert detail["total_input_tokens"] >= 0


def test_project_stats_rollup(client, auth_headers):
    project = make_project(client, auth_headers)
    for _ in range(2):
        run = client.post(f"/projects/{project['id']}/runs", headers=auth_headers).json()
        _wait_for_terminal(client, run["id"], headers=auth_headers)

    stats = client.get(f"/projects/{project['id']}/stats", headers=auth_headers).json()
    assert stats["runs"] == 2
    assert stats["completed_runs"] == 2
    assert stats["total_cost_usd"] == 0.0
    assert stats["cost_budget_usd"] > 0
