"""Rate limiting: keyed on API key, enforced on mutations, configurable."""

from conftest import make_project

from app.main import app


def test_run_creation_rate_limited(client, auth_headers, monkeypatch):
    from app.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "rate_limit_runs", "3/minute")
    app.state.limiter.enabled = True
    try:
        project = make_project(client, auth_headers)
        for _ in range(3):
            response = client.post(f"/projects/{project['id']}/runs", headers=auth_headers)
            assert response.status_code in (200, 201)
        blocked = client.post(f"/projects/{project['id']}/runs", headers=auth_headers)
        assert blocked.status_code == 429
    finally:
        app.state.limiter.enabled = False


def test_rate_limits_keyed_per_client(client, auth_headers, monkeypatch):
    """Different keys have independent counters."""
    from app.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "rate_limit_runs", "1/minute")
    app.state.limiter.enabled = True
    try:
        project = make_project(client, auth_headers)
        first = client.post(f"/projects/{project['id']}/runs", headers=auth_headers)
        assert first.status_code in (200, 201)
        assert (
            client.post(f"/projects/{project['id']}/runs", headers=auth_headers).status_code
            == 429
        )
        second_key = client.post(
            "/api-keys", json={"name": "second"}, headers=auth_headers
        ).json()["raw_key"]
        second_headers = {"X-API-Key": second_key}
        assert (
            client.post(
                f"/projects/{project['id']}/runs", headers=second_headers
            ).status_code
            == 201
        )
    finally:
        app.state.limiter.enabled = False
