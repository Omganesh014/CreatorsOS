"""Redis result cache: content-addressed read/write and orchestrator behavior."""

import time

from conftest import make_project

from app.pipeline.cache import cache_get, cache_set, tool_cache_get, tool_cache_set


class _FakeRedis:
    def __init__(self) -> None:
        self.store: dict[str, str] = {}

    def get(self, key: str) -> str | None:
        return self.store.get(key)

    def set(self, key: str, value: str, **kwargs: object) -> None:
        self.store[key] = value


def test_cache_roundtrip(monkeypatch):
    fake = _FakeRedis()
    monkeypatch.setattr("app.pipeline.cache.get_redis", lambda: fake)

    assert cache_get("research", {"niche": "AI"}, {"trend": {"angle": "a"}}) is None
    cache_set("research", {"niche": "AI"}, {"trend": {"angle": "a"}}, {"facts": []})
    assert cache_get("research", {"niche": "AI"}, {"trend": {"angle": "a"}}) == {"facts": []}
    # different input window -> different key -> miss
    assert cache_get("research", {"niche": "AI"}, {"trend": {"angle": "b"}}) is None


def test_cache_disabled_without_redis():
    # Redis is stubbed to None by conftest: lookups miss, writes no-op.
    assert cache_get("research", {}, {}) is None


def test_tool_cache_roundtrip(monkeypatch):
    fake = _FakeRedis()
    monkeypatch.setattr("app.pipeline.cache.get_redis", lambda: fake)

    params = {"query": "AI tools", "max_results": 8}
    assert tool_cache_get("youtube_search", params) is None
    tool_cache_set("youtube_search", params, [{"video_id": "abc"}])
    assert tool_cache_get("youtube_search", params) == [{"video_id": "abc"}]
    # different params -> different key -> miss
    assert tool_cache_get("youtube_search", {"query": "other", "max_results": 8}) is None


def test_cache_hit_skips_agent_but_persists_result(client, auth_headers, monkeypatch):
    """A cached output still produces a completed AgentResult with zero cost."""
    monkeypatch.setattr("app.pipeline.cache.get_redis", lambda: _FakeRedis())
    monkeypatch.setattr("app.pipeline.orchestrator.cache_set", lambda *a, **k: None)
    monkeypatch.setattr(
        "app.pipeline.orchestrator.cache_get",
        lambda agent, config, windowed: (
            {"facts": [{"claim": "cached", "source": "cache"}], "summary": "s"}
            if agent == "research"
            else None
        ),
    )

    project = make_project(client, auth_headers)
    run = client.post(f"/projects/{project['id']}/runs", headers=auth_headers).json()

    start = time.monotonic()
    while time.monotonic() - start < 10:
        detail = client.get(f"/runs/{run['id']}", headers=auth_headers).json()
        if detail.get("status") in ("completed", "failed", "cancelled"):
            break
        time.sleep(0.05)

    assert detail["status"] == "completed"
    research_result = next(r for r in detail["results"] if r["agent"] == "research")
    assert research_result["output"] == {
        "facts": [{"claim": "cached", "source": "cache"}],
        "claims": [],
        "summary": "s",
    }
    assert research_result["cost_usd"] == 0
