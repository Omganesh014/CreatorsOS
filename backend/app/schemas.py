from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

MockStatus = Literal["pending", "running", "completed", "failed", "cancelled"]


class WorkerHealth(BaseModel):
    """Live snapshot of the ARQ worker + queue, from the Redis heartbeat key."""

    alive: bool
    last_heartbeat: str | None = None
    jobs_complete: int = 0
    jobs_failed: int = 0
    jobs_retried: int = 0
    jobs_running: int = 0
    queue_pending: int = 0
    dead_letter: int = 0


class Paginated[T](BaseModel):
    items: list[T]
    total: int
    limit: int
    offset: int


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    niche: str = Field(min_length=1, max_length=100)
    length_minutes: int = Field(ge=1, le=120)
    style: Literal[
        "educational", "storytelling", "listicle", "vlog", "documentary", "tutorial", "opinion"
    ]
    audience: str = Field(min_length=1, max_length=100)
    language: str = Field(min_length=2, max_length=40)
    upload_time: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")


class ProjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    niche: str
    length_minutes: int
    style: str
    audience: str
    language: str
    upload_time: str
    created_at: datetime


class RunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    project_id: str
    status: MockStatus
    error: str | None = None
    parent_run_id: str | None = None
    version: int = 1
    created_at: datetime
    completed_at: datetime | None = None


class ProjectDetail(ProjectOut):
    runs: list[RunOut] = []


class AgentResultOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    agent: str
    status: MockStatus
    contract_version: int = 1
    prompt_version: str = "1.0"
    model: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    artifact_url: str | None = None
    output: dict[str, Any] | None = None
    error: str | None = None
    created_at: datetime


class RunDetail(RunOut):
    results: list[AgentResultOut] = []
    total_cost_usd: float = 0.0
    total_input_tokens: int = 0
    total_output_tokens: int = 0
    # /media URL of <runs/<id>/manifest.json> when the run completed.
    manifest_url: str | None = None


class ProjectStats(BaseModel):
    project_id: str
    runs: int
    completed_runs: int
    failed_runs: int
    cancelled_runs: int
    total_cost_usd: float = 0.0
    total_input_tokens: int = 0
    total_output_tokens: int = 0
    cost_budget_usd: float = 1.0


class ApiKeyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class ApiKeyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    prefix: str
    created_at: datetime
    last_used_at: datetime | None = None
    revoked_at: datetime | None = None


class ApiKeyCreated(ApiKeyOut):
    """Response for key creation: includes the raw key, shown only once."""

    raw_key: str


class RunEvent(BaseModel):
    type: Literal[
        "run_started",
        "agent_started",
        "agent_completed",
        "agent_failed",
        "agent_progress",
        "run_completed",
        "run_failed",
    ]
    run_id: str
    agent: str | None = None
    status: MockStatus
    error: str | None = None
    output: dict[str, Any] | None = None
    progress: float | None = None
    timestamp: str
