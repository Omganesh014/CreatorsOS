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


class Readiness(BaseModel):
    """Redacted, read-only snapshot of what the pipeline can actually do.

    Every field is a boolean, an enum, or a non-secret scalar (model names,
    thresholds, dimensions). It NEVER echoes an API key, token, or secret —
    only whether each one is present — so the UI can render a "real-mode
    readiness" panel without exposing credentials. Booleans answer the
    creator's real questions: *are we running for real, which providers will
    run, and will this actually upload?*
    """

    # Mode
    mock: bool
    # LLM (script/research/SEO/quality)
    llm_provider: str = "gemini"
    gemini: bool
    gemini_model: str
    gemini_model_strong: str
    openai: bool = False
    openai_model: str = "gpt-4o"
    groq: bool = False
    groq_model: str = "llama-3.3-70b-versatile"
    llm_ready: bool = False
    # Narration chain: ElevenLabs -> edge-tts (free) -> synthetic
    elevenlabs: bool
    edge_tts: bool = True
    voice_ready: bool
    # Footage: avatar -> Pexels -> generated stills
    pexels: bool
    avatar_enabled: bool
    avatar_provider: str
    avatar_ready: bool
    footage_ready: bool
    # Media enhancements
    video_orientation: str = "landscape"
    bg_music_enabled: bool = False
    stt_provider: str = "none"
    # Publish
    youtube_upload_enabled: bool
    youtube_ready: bool
    youtube_privacy_status: str
    # Whether a completed, approved run would publish (creds + enabled).
    # The quality gate still applies at run time — see ``can_upload`` note.
    can_upload: bool
    # Quality gate
    quality_approve_threshold: int
    quality_revise_threshold: int
    # Budget / render
    cost_budget_usd: float
    render_width: int
    render_height: int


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


class UserOut(BaseModel):
    """Public shape of a signed-in browser user (never secrets)."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str
    name: str | None = None
    avatar_url: str | None = None
    is_admin: bool


class MediaTokenOut(BaseModel):
    """Short-lived signed token granting read access to /media artifacts."""

    token: str
    expires_at: datetime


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


UploadState = Literal["not_started", "uploading", "uploaded", "published", "failed"]


class UploadRecordOut(BaseModel):
    """Durable publish state for a run — the answer to "did this go out?".

    Backed by ``video_uploads`` rather than the upload AgentResult, so it stays
    true across worker crashes and stage re-runs. ``published`` is the field to
    trust: when it is true the video exists on YouTube and no retry will upload
    it again.
    """

    model_config = ConfigDict(from_attributes=True)

    run_id: str
    status: UploadState
    published: bool
    attempts: int = 0
    video_id: str | None = None
    video_url: str | None = None
    studio_url: str | None = None
    privacy_status: str | None = None
    video_bytes: int | None = None
    error: str | None = None
    # True when a resumable session is stored: an interrupted upload will be
    # resumed rather than restarted.
    has_session: bool = False
    # Content hash of (run, video bytes) — the idempotency boundary. Not a
    # secret; it identifies which artifact was published.
    idempotency_key: str | None = None
    created_at: str | None = None
    updated_at: str | None = None
    uploaded_at: str | None = None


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
