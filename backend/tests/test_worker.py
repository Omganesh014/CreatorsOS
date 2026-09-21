"""Worker durability: transient retries, dead-lettering, and the /system surface."""

import asyncio
import json

import pytest
from arq.worker import Retry

import worker
from app.schemas import WorkerHealth

RUN_ID = "run-1"
CONFIG = {"name": "n", "niche": "pipeline test"}


class FakeRedis:
    """Tiny dict-backed stand-in for the redis methods the worker/system use."""

    def __init__(self, data: dict | None = None) -> None:
        self.data: dict = data or {}

    def get(self, key: str) -> bytes | None:
        value = self.data.get(key)
        if isinstance(value, bytes):
            return value
        return value.encode() if isinstance(value, str) else None

    def zcard(self, key: str) -> int:
        return len(self.data.get(key, {}))

    def llen(self, key: str) -> int:
        return len(self.data.get(key, []))

    def lpush(self, key: str, value: str) -> int:
        self.data.setdefault(key, []).insert(0, value)
        return 1

    def expire(self, key: str, ttl: int) -> int:
        return 1


def _ctx(redis: object) -> dict:
    return {"job_id": "job-1", "job_try": 1, "redis": redis}


# --- is_transient ---------------------------------------------------------


def test_is_transient_true_for_infra_flaps() -> None:
    from redis.exceptions import ConnectionError as RedisConnectionError
    from sqlalchemy.exc import OperationalError

    assert worker.is_transient(ConnectionError("boom"))
    assert worker.is_transient(TimeoutError("boom"))
    assert worker.is_transient(RedisConnectionError("boom"))
    assert worker.is_transient(OperationalError("stmt", {}, ConnectionError()))
    assert worker.is_transient(OSError("network unreachable"))


def test_is_transient_false_for_logic_errors() -> None:
    from sqlalchemy.exc import IntegrityError

    assert not worker.is_transient(ValueError("bad input"))
    assert not worker.is_transient(KeyError("missing"))
    assert not worker.is_transient(IntegrityError("stmt", {}, ValueError()))
    assert not worker.is_transient(BlockingIOError())


# --- job retry / dead-letter ----------------------------------------------


def test_run_pipeline_job_retries_transient(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*args, **kwargs):
        raise ConnectionError("redis unreachable")

    monkeypatch.setattr(worker, "run_pipeline", boom)
    redis = FakeRedis()

    with pytest.raises(Retry) as exc_info:
        asyncio.run(worker.run_pipeline_job(_ctx(redis), RUN_ID, CONFIG))

    retry = exc_info.value
    assert retry.defer_score == 10_000  # MULT * job_try(1)
    assert redis.data == {}, "transient errors must not be dead-lettered"


def test_run_pipeline_job_retry_backs_off_per_attempt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def boom(*args, **kwargs):
        raise TimeoutError("provider timeout")

    monkeypatch.setattr(worker, "run_pipeline", boom)
    ctx = _ctx(FakeRedis())
    ctx["job_try"] = 3

    with pytest.raises(Retry) as exc_info:
        asyncio.run(worker.run_pipeline_job(ctx, RUN_ID, CONFIG))
    assert exc_info.value.defer_score == 30_000


def test_run_pipeline_job_dead_letters_fatal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def boom(*args, **kwargs):
        raise ValueError("provider returned garbage")

    monkeypatch.setattr(worker, "run_pipeline", boom)
    redis = FakeRedis()

    with pytest.raises(ValueError):
        asyncio.run(worker.run_pipeline_job(_ctx(redis), RUN_ID, CONFIG))

    entries = redis.data.get(worker.DEAD_LETTER_KEY, [])
    assert len(entries) == 1
    record = json.loads(entries[0])
    assert record["run_id"] == RUN_ID
    assert record["error_type"] == "ValueError"
    assert record["error"] == "provider returned garbage"
    assert record["job_try"] == 1


def test_run_pipeline_job_dead_letters_async_redis(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeAsyncRedis:
        def __init__(self) -> None:
            self.data: dict = {}

        async def lpush(self, key: str, value: str) -> int:
            self.data.setdefault(key, []).insert(0, value)
            return 1

        async def expire(self, key: str, ttl: int) -> int:
            return 1

    def boom(*args, **kwargs):
        raise ValueError("coroutine test error")

    monkeypatch.setattr(worker, "run_pipeline", boom)
    redis = FakeAsyncRedis()

    with pytest.raises(ValueError):
        asyncio.run(worker.run_pipeline_job(_ctx(redis), RUN_ID, CONFIG))

    entries = redis.data.get(worker.DEAD_LETTER_KEY, [])
    assert len(entries) == 1
    record = json.loads(entries[0])
    assert record["run_id"] == RUN_ID
    assert record["error"] == "coroutine test error"



def test_run_pipeline_job_returns_ok_on_success(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple] = []

    def success(run_id: str, cfg: dict, *, resume_from: str | None) -> bytes:
        calls.append((run_id, cfg, resume_from))
        return b"ok"

    monkeypatch.setattr(worker, "run_pipeline", success)

    result = asyncio.run(
        worker.run_pipeline_job(_ctx(FakeRedis()), RUN_ID, CONFIG, resume_from="agent_2")
    )
    assert result == b"ok"
    assert calls == [(RUN_ID, CONFIG, "agent_2")]


# --- /system/worker endpoint ----------------------------------------------


def _patch_redis(monkeypatch: pytest.MonkeyPatch, redis: object) -> None:
    monkeypatch.setattr("app.api.system.get_redis", lambda: redis)


def test_worker_health_alive(client, auth_headers: dict, monkeypatch) -> None:
    fake = FakeRedis(
        {
            "arq:health": (
                "Aug-05 12:34:56 j_complete=7 j_failed=1 j_retried=2 j_ongoing=1 queued=3"
            ),
            "arq:queue": {"job:b": 2, "job:c": 3},
            "arq:deadletter": [json.dumps({"run_id": RUN_ID})] * 2,
        }
    )
    _patch_redis(monkeypatch, fake)

    response = client.get("/system/worker", headers=auth_headers)
    assert response.status_code == 200
    body = WorkerHealth(**response.json())
    assert body.alive is True
    assert body.last_heartbeat == "Aug-05 12:34:56"
    assert body.jobs_complete == 7
    assert body.jobs_failed == 1
    assert body.jobs_retried == 2
    assert body.jobs_running == 1
    assert body.queue_pending == 2
    assert body.dead_letter == 2


def test_worker_health_dead_without_heartbeat(
    client, auth_headers: dict, monkeypatch
) -> None:
    _patch_redis(monkeypatch, FakeRedis({"arq:deadletter": ["x"]}))

    response = client.get("/system/worker", headers=auth_headers)
    assert response.status_code == 200
    body = WorkerHealth(**response.json())
    assert body.alive is False
    assert body.dead_letter == 1
    assert body.queue_pending == 0


def test_worker_health_degrades_without_redis(
    client, auth_headers: dict, monkeypatch
) -> None:
    _patch_redis(monkeypatch, None)

    response = client.get("/system/worker", headers=auth_headers)
    assert response.status_code == 200
    assert WorkerHealth(**response.json()).alive is False


def test_worker_health_requires_auth(client, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "auth_mode", "oauth")
    assert client.get("/system/worker").status_code == 401
