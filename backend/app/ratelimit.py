"""Shared rate limiter instance (slowapi) and key derivation.

Rate limits are keyed on the API key when present, falling back to the
client IP (ADR-0002). Counters live in Redis (``storage_uri`` = Redis URL),
so they survive restarts and are shared across API workers. If Redis is
unreachable the storage degrades to a per-process in-memory store instead
of erroring, so rate limiting never fails closed — consistent with the
service's best-effort Redis usage elsewhere. The worker executes jobs via
the queue and is not subject to these HTTP limits.
"""

import time

from fastapi import Request
from limits.storage import SCHEMES, MemoryStorage, RedisStorage, Storage
from redis import Redis
from slowapi import Limiter
from slowapi.util import get_remote_address

from app.config import get_settings
from app.security import hash_api_key

REDIS_STORAGE_TIMEOUT_S = 2
REDIS_PROBE_TIMEOUT_S = 0.5
REDIS_PROBE_INTERVAL_S = 5.0


class _RedisWithMemoryFallback(Storage):
    """limits storage that proxies every call to Redis and falls back to a
    per-process ``MemoryStorage`` when a Redis call raises.

    Registered under the ``redis`` scheme so ``slowapi`` builds it from the
    configured Redis URL; the fallback keeps rate limits enforced but
    process-local during a Redis outage. Subclasses ``Storage`` so the
    instance satisfies ``limits``' isinstance checks.

    Redis is only attempted when a lightweight probe recently succeeded, so
    an unreachable Redis costs a few hundred milliseconds once per probe
    interval instead of blocking every request.
    """

    def __init__(self, uri: str, **options: object) -> None:
        super().__init__(uri=uri)
        self._uri = uri
        self._redis = RedisStorage(uri, **options)
        self._memory = MemoryStorage()
        self._probe = Redis.from_url(
            uri,
            socket_connect_timeout=REDIS_PROBE_TIMEOUT_S,
            socket_timeout=REDIS_PROBE_TIMEOUT_S,
        )
        self._redis_ok = False
        self._last_probe = 0.0

    def __getattr__(self, name: str):
        def call(*args: object, **kwargs: object):
            if self._use_redis():
                try:
                    return getattr(self._redis, name)(*args, **kwargs)
                except Exception:  # noqa: BLE001 - never fail closed on Redis
                    self._redis_ok = False
            return getattr(self._memory, name)(*args, **kwargs)

        return call

    def _use_redis(self) -> bool:
        now = time.monotonic()
        if self._redis_ok:
            self._last_probe = now
            return True
        if now - self._last_probe < REDIS_PROBE_INTERVAL_S:
            return False
        self._last_probe = now
        try:
            self._probe.ping()
            self._redis_ok = True
            return True
        except Exception:  # noqa: BLE001 - probe failure means fall back
            return False

    @property
    def base_exceptions(self) -> type[Exception]:
        return Exception

    def incr(self, key: str, expiry: int, amount: int = 1) -> int:
        return self.__getattr__("incr")(key, expiry, amount)

    def get(self, key: str) -> int:
        return self.__getattr__("get")(key)

    def get_expiry(self, key: str) -> float:
        return self.__getattr__("get_expiry")(key)

    def check(self) -> bool:
        return self.__getattr__("check")()

    def clear(self, key: str) -> None:
        self.__getattr__("clear")(key)

    def reset(self) -> int | None:
        return self.__getattr__("reset")()


SCHEMES["redis"] = _RedisWithMemoryFallback


def _rate_limit_key(request: Request) -> str:
    api_key = request.headers.get("X-API-Key")
    if api_key:
        return f"key:{hash_api_key(api_key)[:16]}"
    return f"ip:{get_remote_address(request)}"


_settings = get_settings()
limiter = Limiter(
    key_func=_rate_limit_key,
    enabled=_settings.rate_limit_enabled,
    storage_uri=_settings.redis_url,
    storage_options={
        "socket_connect_timeout": REDIS_STORAGE_TIMEOUT_S,
        "socket_timeout": REDIS_STORAGE_TIMEOUT_S,
    },
)
