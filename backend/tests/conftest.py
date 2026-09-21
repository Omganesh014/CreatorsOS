import os
import tempfile

os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["REDIS_URL"] = "redis://localhost:6399/0"
os.environ["MOCK_DELAY_MS"] = "0"
os.environ["MOCK_MODE"] = "true"
os.environ["RATE_LIMIT_ENABLED"] = "false"
# Tests always exercise the real auth flow (OAuth + API keys), regardless of
# a developer's local AUTH_MODE=dev in ../.env.
os.environ["AUTH_MODE"] = "oauth"

# The bootstrap fixture creates the first key via the bootstrap rule (empty
# table); a real BOOTSTRAP_API_KEY in .env would pre-seed the shared in-memory
# DB at startup and break that fixture.
os.environ["BOOTSTRAP_API_KEY"] = ""
# Tiny render output so pipeline tests stay fast (ffmpeg, 24fps).
os.environ["RENDER_WIDTH"] = "320"
os.environ["RENDER_HEIGHT"] = "180"
# Isolate rendered artifacts per test run (read at Settings() creation, so
# this must happen before app imports).
os.environ["MEDIA_DIR"] = tempfile.mkdtemp(prefix="creatoros-test-media-")

import pytest
from fastapi.testclient import TestClient

from app.db import Base, get_engine
from app.main import app
from app.ratelimit import limiter


@pytest.fixture()
def client() -> TestClient:
    Base.metadata.create_all(bind=get_engine())
    limiter.reset()
    with TestClient(app) as test_client:
        yield test_client
    limiter.reset()
    Base.metadata.drop_all(bind=get_engine())


@pytest.fixture()
def api_key(client: TestClient) -> str:
    """Bootstrap the first API key (allowed while the table is empty)."""
    response = client.post("/api-keys", json={"name": "test-key"})
    assert response.status_code == 201, response.text
    return response.json()["raw_key"]


@pytest.fixture()
def auth_headers(api_key: str) -> dict:
    return {"X-API-Key": api_key}


@pytest.fixture(autouse=True)
def no_redis(monkeypatch: pytest.MonkeyPatch) -> None:
    """Disable Redis in tests: publishes become no-ops, enqueue falls back
    to in-process execution, and SSE exercises its DB-polling fallback —
    which are the behaviors under test anyway."""

    for target in (
        "app.redis",
        "app.pipeline.events",
        "app.pipeline.cache",
        "app.api.stream",
    ):
        monkeypatch.setattr(f"{target}.get_redis", lambda: None)

    async def _no_enqueue(*args: object, **kwargs: object) -> bool:
        return False

    monkeypatch.setattr("app.api.projects.enqueue_run", _no_enqueue)
    monkeypatch.setattr("app.api.runs.enqueue_run", _no_enqueue)


def make_project(client: TestClient, headers: dict | None = None, **overrides) -> dict:
    payload = {
        "name": "Test project",
        "niche": "AI tools for creators",
        "length_minutes": 1,
        "style": "educational",
        "audience": "beginner creators",
        "language": "English",
        "upload_time": "18:00",
        **overrides,
    }
    response = client.post("/projects", json=payload, headers=headers or {})
    assert response.status_code == 201, response.text
    return response.json()
