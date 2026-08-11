"""Metrics: /metrics exposition, pipeline counters, worker gauges."""

import asyncio
import time

import httpx
from prometheus_client.parser import text_string_to_metric_families

import worker


class AsyncFakeRedis:
    """Async stand-in for the ARQ pool the worker's metrics loop reads."""

    def __init__(self, data: dict | None = None) -> None:
        self.data: dict = data or {}

    async def get(self, key: str) -> bytes | None:
        value = self.data.get(key)
        if isinstance(value, bytes):
            return value
        return value.encode() if isinstance(value, str) else None

    async def zcard(self, key: str) -> int:
        return len(self.data.get(key, {}))

    async def llen(self, key: str) -> int:
        return len(self.data.get(key, []))


def _metric_samples(families, name: str) -> list[dict]:
    normalized = name[:-6] if name.endswith("_total") else name
    for family in families:
        if family.name == normalized:
            return [dict(s.labels, value=s.value) for s in family.samples]
    return []


def test_metrics_endpoint_exposes_series(client) -> None:
    response = client.get("/metrics")
    assert response.status_code == 200
    text = response.text
    for series in (
        "creatoros_runs_total",
        "creatoros_agents_total",
        "creatoros_llm_calls_total",
        "creatoros_tool_calls_total",
        "creatoros_cache_hits_total",
        "creatoros_rate_limit_rejections_total",
        "creatoros_run_duration_seconds",
    ):
        assert series in text, f"{series} missing from /metrics"


def _run_until_complete(client, project_id: str, headers: dict) -> None:
    response = client.post(f"/projects/{project_id}/runs", headers=headers)
    assert response.status_code == 201, response.text
    run_id = response.json()["id"]
    for _ in range(50):
        detail = client.get(f"/runs/{run_id}", headers=headers).json()
        if detail["status"] in ("completed", "failed", "cancelled"):
            return
        time.sleep(0.05)
    raise AssertionError(f"run {run_id} did not finish")


def _completed_value(samples: list[dict]) -> float:
    return sum(s["value"] for s in samples if s["status"] == "completed")


def test_run_increments_run_and_agent_counters(client, auth_headers: dict) -> None:
    before = _metric_samples(
        text_string_to_metric_families(client.get("/metrics").text),
        "creatoros_runs_total",
    )
    before_completed = _completed_value(before)

    project = client.post(
        "/projects",
        json={
            "name": "metrics probe",
            "niche": "pipeline test",
            "length_minutes": 5,
            "style": "educational",
            "audience": "creators",
            "language": "English",
            "upload_time": "18:00",
        },
        headers=auth_headers,
    ).json()
    _run_until_complete(client, project["id"], auth_headers)

    # The DB flips to "completed" a moment before the pipeline's finally-block
    # increments the counters, so wait for the metric itself to move.
    for _ in range(50):
        after = _metric_samples(
            text_string_to_metric_families(client.get("/metrics").text),
            "creatoros_runs_total",
        )
        if _completed_value(after) > before_completed:
            break
        time.sleep(0.05)
    assert _completed_value(after) > before_completed

    agents = _metric_samples(
        text_string_to_metric_families(client.get("/metrics").text),
        "creatoros_agents_total",
    )
    trend_done = [s for s in agents if s["agent"] == "trend" and s["status"] == "completed"]
    assert trend_done, "trend agent completion must be recorded"


def test_tool_request_records_outcome(monkeypatch) -> None:
    from app.metrics import TOOLS
    from app.pipeline import tools

    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(502, text="flap")
        return httpx.Response(200, text="{}")

    monkeypatch.setattr(
        tools, "_client", lambda: httpx.Client(transport=httpx.MockTransport(handler))
    )
    monkeypatch.setattr(tools.time, "sleep", lambda _: None)
    monkeypatch.setattr(
        tools, "get_settings", lambda: type("S", (), {"youtube_api_key": "k"})()
    )

    counter = TOOLS.labels(tool="youtube_search", outcome="ok")
    before = counter._value.get()
    tools._youtube_search("query", 5)
    assert counter._value.get() == before + 1


def test_refresh_metrics_sets_gauges() -> None:
    from app.metrics import DEAD_LETTER, QUEUE_PENDING, REDIS_AVAILABLE, WORKER_ALIVE

    redis = AsyncFakeRedis(
        {
            "arq:health": (
                "Aug-05 12:00:00 j_complete=0 j_failed=0 j_retried=0 j_ongoing=0 queued=0"
            ),
            "arq:queue": {"a": 1},
            "arq:deadletter": ["x"],
        }
    )
    asyncio.run(worker._refresh_metrics(redis))
    assert WORKER_ALIVE._value.get() == 1
    assert QUEUE_PENDING._value.get() == 1
    assert DEAD_LETTER._value.get() == 1
    assert REDIS_AVAILABLE._value.get() == 1

    asyncio.run(worker._refresh_metrics(AsyncFakeRedis()))
    assert WORKER_ALIVE._value.get() == 0
    assert REDIS_AVAILABLE._value.get() == 1


def test_refresh_metrics_degrades_on_redis_failure() -> None:
    from app.metrics import REDIS_AVAILABLE

    class BrokenRedis:
        async def get(self, key: str) -> None:
            raise ConnectionError("down")

    asyncio.run(worker._refresh_metrics(BrokenRedis()))
    assert REDIS_AVAILABLE._value.get() == 0
