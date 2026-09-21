"""API-key auth: bootstrap, hashing, gating (ADR-0002)."""

from conftest import make_project

from app.security import generate_api_key, hash_api_key, key_prefix


def test_generate_hash_roundtrip():
    raw, key_hash = generate_api_key()
    assert raw.startswith("cos_")
    assert len(raw) > 40
    assert hash_api_key(raw) == key_hash
    assert key_prefix(raw) == raw[: len("cos_") + 10]
    assert key_hash != raw


def test_bootstrap_creates_first_key(client):
    response = client.post("/api-keys", json={"name": "first"})
    assert response.status_code == 201
    body = response.json()
    assert body["raw_key"].startswith("cos_")
    assert body["name"] == "first"
    assert "key_hash" not in body


def test_second_key_requires_existing_key(client, api_key):
    # Bootstrap is closed: without a key the second creation is rejected.
    response = client.post("/api-keys", json={"name": "second"})
    assert response.status_code == 401

    response = client.post(
        "/api-keys", json={"name": "second"}, headers={"X-API-Key": api_key}
    )
    assert response.status_code == 201
    assert response.json()["raw_key"].startswith("cos_")


def test_mutations_require_valid_key(client, auth_headers):
    # no key
    response = client.post("/projects", json={"name": "x", "niche": "y"})
    assert response.status_code == 401
    # bogus key
    response = client.post(
        "/projects",
        json={"name": "x", "niche": "y"},
        headers={"X-API-Key": "cos_boguskey"},
    )
    assert response.status_code == 401
    # wrong prefix
    response = client.post(
        "/projects",
        json={"name": "x", "niche": "y"},
        headers={"X-API-Key": "nope-123"},
    )
    assert response.status_code == 401
    # valid key
    assert client.post(
        "/projects",
        json={
            "name": "x",
            "niche": "y",
            "length_minutes": 10,
            "style": "educational",
            "audience": "a",
            "language": "English",
            "upload_time": "18:00",
        },
        headers=auth_headers,
    ).status_code == 201


def test_reads_stay_open_without_key(client, auth_headers, monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "auth_mode", "dev")
    make_project(client, auth_headers)
    assert client.get("/projects").status_code == 200
    assert client.get("/projects").json()["total"] == 1


def test_revoked_key_rejected(client, auth_headers):
    project = make_project(client, auth_headers)
    key_id = client.get("/api-keys", headers=auth_headers).json()[0]["id"]
    assert client.delete(f"/api-keys/{key_id}", headers=auth_headers).status_code == 204

    response = client.post(f"/projects/{project['id']}/runs", headers=auth_headers)
    assert response.status_code == 401

    # revoked keys no longer appear in listings
    remaining = client.get("/api-keys", headers=auth_headers)
    # bootstrap closed again: no keys left -> any call is 401 (empty table guard)
    assert remaining.status_code == 401 or remaining.json() == []


def test_unknown_key_management_rejected(client, api_key):
    headers = {"X-API-Key": api_key}
    assert client.delete("/api-keys/nonexistent", headers=headers).status_code == 404
