"""Prometheus metrics (always-on, no configuration required).

Counters/histograms tick from the pipeline; gauges for worker liveness,
queue depth, dead letters, and Redis availability are maintained by a
background task in ``worker.py``. The backend exposes everything on
``GET /metrics``; the worker runs its own tiny metrics HTTP server on
``METRICS_PORT`` (default 8001) because it serves no API.
"""

from prometheus_client import Counter, Gauge, Histogram

RUNS = Counter(
    "creatoros_runs_total", "Pipeline runs by terminal status", ["status"]
)
RUN_DURATION = Histogram(
    "creatoros_run_duration_seconds",
    "Pipeline run wall time",
    buckets=(5, 10, 30, 60, 120, 300, 600, 1200, float("inf")),
)
AGENTS = Counter(
    "creatoros_agents_total", "Agent attempts by agent and status", ["agent", "status"]
)
AGENT_DURATION = Histogram(
    "creatoros_agent_duration_seconds",
    "Agent attempt duration (wall time per run attempt)",
    ["agent"],
    buckets=(1, 2, 5, 10, 20, 40, 80, 160, float("inf")),
)
LLM_CALLS = Counter(
    "creatoros_llm_calls_total", "LLM call attempts", ["model"]
)
LLM_TOKENS = Counter(
    "creatoros_llm_tokens_total", "LLM tokens, by direction", ["type"]
)
LLM_COST = Counter("creatoros_llm_cost_usd_total", "Accumulated LLM spend in USD")
TOOLS = Counter(
    "creatoros_tool_calls_total", "External tool call outcomes", ["tool", "outcome"]
)
CACHE_HITS = Counter(
    "creatoros_cache_hits_total", "Cache hits, by cache kind", ["kind"]
)
RATE_LIMIT_REJECTIONS = Counter(
    "creatoros_rate_limit_rejections_total", "HTTP 429 rate-limit rejections", ["scope"]
)

WORKER_ALIVE = Gauge("creatoros_worker_alive", "1 while the worker's heartbeat is fresh")
QUEUE_PENDING = Gauge("creatoros_queue_pending", "Jobs currently waiting in the ARQ queue")
DEAD_LETTER = Gauge("creatoros_dead_letter", "Entries in the dead-letter list")
REDIS_AVAILABLE = Gauge("creatoros_redis_available", "1 when Redis reads succeed")
