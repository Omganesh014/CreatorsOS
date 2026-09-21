"""Browser auth: OAuth/OIDC flow, sessions, ownership, media + metrics gates."""

import pytest
from conftest import make_project
from fastapi.testclient import TestClient

from app.auth import STATE_COOKIE
from app.config import get_settings


@pytest.fixture()
def oauth(monkeypatch: pytest.MonkeyPatch):
    """Enable Google OAuth on the cached settings for these tests."""
    settings = get_settings()
    monkeypatch.setattr(settings, "google_client_id", "test-client")
    monkeypatch.setattr(settings, "google_client_secret", "test-secret")
    monkeypatch.setattr(settings, "cors_origins", ["http://localhost:3000"])
    return settings


def _fake_provider(monkeypatch: pytest.MonkeyPatch, email: str) -> None:
    """Stub Google's token + userinfo endpoints (no network)."""

    class _Response:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return self._data  # type: ignore[attr-defined]

    def fake_post(*args: object, **kwargs: object) -> _Response:
        response = _Response()
        response._data = {"access_token": "fake-access-token"}
        return response

    def fake_get(*args: object, **kwargs: object) -> _Response:
        sub = f"sub-for-{email}"
        response = _Response()
        response._data = {
            "sub": sub,
            "email": email,
            "name": email.split("@")[0],
            "picture": f"https://photos/{sub}.png",
        }
        return response

    monkeypatch.setattr("app.auth.httpx.post", fake_post)
    monkeypatch.setattr("app.auth.httpx.get", fake_get)


def _sign_in(client: TestClient, monkeypatch: pytest.MonkeyPatch, email: str) -> None:
    _fake_provider(monkeypatch, email)
    login = client.get("/auth/login", follow_redirects=False)
    assert login.status_code == 307, login.text
    assert "accounts.google.com" in login.headers["location"]
    state_cookie = client.cookies.get(STATE_COOKIE)
    assert state_cookie, "login must set the CSRF state cookie"
    state = state_cookie.split("|")[0]

    callback = client.get(
        f"/auth/callback?code=good&state={state}", follow_redirects=False
    )
    assert callback.status_code == 307, callback.text
    # Lands on the frontend app with a session cookie set.
    assert callback.headers["location"].startswith("http://localhost:3000/")
    assert client.cookies.get(get_settings().session_cookie_name)


def test_login_requires_configuration(client: TestClient) -> None:
    settings = get_settings()
    if settings.oauth_enabled:
        pytest.skip("local .env has OAuth configured")
    response = client.get("/auth/login", follow_redirects=False)
    assert response.status_code == 503


def test_callback_rejects_bad_state(client: TestClient, oauth) -> None:
    response = client.get(
        "/auth/callback?code=good&state=forged", follow_redirects=False
    )
    assert response.status_code == 400


def test_full_sign_in_flow_mints_admin_session(
    client: TestClient, oauth, monkeypatch: pytest.MonkeyPatch
) -> None:
    _sign_in(client, monkeypatch, "owner@test.dev")

    me = client.get("/auth/me")
    assert me.status_code == 200, me.text
    body = me.json()
    assert body["email"] == "owner@test.dev"
    # The very first account bootstraps as admin.
    assert body["is_admin"] is True


def test_logout_revokes_session(
    client: TestClient, oauth, monkeypatch: pytest.MonkeyPatch
) -> None:
    _sign_in(client, monkeypatch, "logout@test.dev")
    assert client.get("/auth/me").status_code == 200

    assert client.post("/auth/logout").status_code == 200
    assert client.get("/auth/me").status_code == 401


def test_me_rejects_api_key_identity(client: TestClient, auth_headers: dict) -> None:
    # /auth/me needs a browser user; an operator API key is not one.
    assert client.get("/auth/me", headers=auth_headers).status_code == 403


def test_projects_are_scoped_to_their_owner(
    client: TestClient,
    oauth,
    monkeypatch: pytest.MonkeyPatch,
    api_key: str,
) -> None:
    owner = TestClient(app=client.app)  # separate cookie jar per user
    other = TestClient(app=client.app)
    _sign_in(owner, monkeypatch, "owner@test.dev")
    _sign_in(other, monkeypatch, "other@test.dev")

    project = make_project(owner)

    # Owner sees it...
    assert owner.get("/projects").json()["total"] == 1
    assert owner.get(f"/projects/{project['id']}").status_code == 200
    # ...the second user does NOT (404 hides existence)...
    assert other.get("/projects").json()["total"] == 0
    assert other.get(f"/projects/{project['id']}").status_code == 404
    assert other.post(f"/projects/{project['id']}/runs").status_code == 404
    # ...but the operator API key sees everything.
    headers = {"X-API-Key": api_key}
    assert client.get("/projects", headers=headers).json()["total"] >= 1


def test_media_is_protected(
    client: TestClient,
    oauth,
    monkeypatch: pytest.MonkeyPatch,
    auth_headers: dict,
) -> None:
    from pathlib import Path

    media_file = Path(get_settings().media_dir) / "probe.txt"
    media_file.write_text("rendered artifact", encoding="utf-8")

    # Anonymous reads are rejected.
    assert client.get("/media/probe.txt").status_code == 401

    # A valid API key works (header-based clients).
    assert client.get("/media/probe.txt", headers=auth_headers).status_code == 200

    # <img>/<video> tags cannot send headers: the signed token path works.
    token_response = client.get("/auth/media-token", headers=auth_headers)
    assert token_response.status_code == 200
    token = token_response.json()["token"]
    assert client.get(f"/media/probe.txt?t={token}").status_code == 200
    # Tampered tokens are rejected.
    tampered = ("0" * (len(token) - 1)) + ("1" if token[-1] != "1" else "2")
    assert client.get(f"/media/probe.txt?t={tampered}").status_code == 401


def test_metrics_token_gate(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "metrics_token", "prom-secret")

    assert client.get("/metrics").status_code == 401
    ok = client.get("/metrics", headers={"Authorization": "Bearer prom-secret"})
    assert ok.status_code == 200


# ---------------------------------------------------------------------------
# AUTH_MODE=dev: login-free development (identity injected, authz still real)
# ---------------------------------------------------------------------------


def test_dev_mode_injects_deterministic_admin_user(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "auth_mode", "dev")

    # No cookie, no API key — the dev principal is injected by the backend.
    me = client.get("/auth/me")
    assert me.status_code == 200
    body = me.json()
    assert body["email"] == "dev@creatoros.local"
    assert body["is_admin"] is True

    # Deterministic across requests.
    again = client.get("/auth/me").json()
    assert again["id"] == body["id"]

    # Mutations that used to require a key now just work.
    project = make_project(client)
    assert project["name"] == "Test project"


def test_dev_mode_still_exercises_ownership(
    client: TestClient,
    oauth,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Projects created in dev mode belong to the dev user; a *real* OAuth
    user (non-admin) must not see them — authorization is NOT bypassed."""
    settings = get_settings()
    monkeypatch.setattr(settings, "auth_mode", "dev")
    dev_project = make_project(client)

    # Back to oauth mode: sign in as an ordinary (second) account.
    monkeypatch.setattr(settings, "auth_mode", "oauth")
    human = TestClient(app=client.app)
    _sign_in(human, monkeypatch, "human@test.dev")  # not the first user → not admin

    # The dev-owned project is invisible to them...
    assert human.get("/projects").json()["total"] == 0
    assert human.get(f"/projects/{dev_project['id']}").status_code == 404
    assert human.post(f"/projects/{dev_project['id']}/runs").status_code == 404

    # ...and they can create their own, which the anonymous/dev caller
    # (admin) CAN see because admins see everything.
    make_project(human)
    assert human.get("/projects").json()["total"] == 1

    monkeypatch.setattr(settings, "auth_mode", "dev")
    assert client.get("/projects").json()["total"] >= 2


def test_unauthenticated_caller_cannot_see_projects_in_oauth_mode(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "auth_mode", "oauth")
    anon = TestClient(app=client.app)
    assert anon.get("/projects").json()["total"] == 0
    assert anon.get("/projects/non-existent").status_code == 404




