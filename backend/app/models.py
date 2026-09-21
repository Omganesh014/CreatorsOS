import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.pipeline.base import CONTRACT_VERSION


def _uuid() -> str:
    return str(uuid.uuid4())


def _now() -> datetime:
    return datetime.now(UTC)


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(120))
    niche: Mapped[str] = mapped_column(String(100))
    length_minutes: Mapped[int] = mapped_column(Integer)
    style: Mapped[str] = mapped_column(String(40))
    audience: Mapped[str] = mapped_column(String(100))
    language: Mapped[str] = mapped_column(String(40))
    upload_time: Mapped[str] = mapped_column(String(5))
    # Owning browser user (OAuth sessions). Null for operator/API-key-created
    # projects, which every authenticated identity may see.
    owner_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id"), nullable=True, index=True
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    owner: Mapped["User"] = relationship(back_populates="projects")
    runs: Mapped[list["Run"]] = relationship(
        back_populates="project", cascade="all, delete-orphan", order_by="Run.created_at"
    )


class Run(Base):
    __tablename__ = "runs"
    __table_args__ = (
        # idempotent run creation: NULL keys stay distinct (Postgres + SQLite)
        UniqueConstraint("project_id", "idempotency_key", name="uq_runs_idempotency"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    parent_run_id: Mapped[str | None] = mapped_column(
        ForeignKey("runs.id"), nullable=True, index=True
    )
    version: Mapped[int] = mapped_column(Integer, default=1)
    idempotency_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    project: Mapped["Project"] = relationship(back_populates="runs")
    results: Mapped[list["AgentResult"]] = relationship(
        back_populates="run", cascade="all, delete-orphan", order_by="AgentResult.created_at"
    )
    uploads: Mapped[list["VideoUpload"]] = relationship(
        back_populates="run", cascade="all, delete-orphan", order_by="VideoUpload.created_at"
    )


class AgentResult(Base):
    __tablename__ = "agent_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id"), index=True)
    agent: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(20))
    contract_version: Mapped[int] = mapped_column(Integer, default=CONTRACT_VERSION)
    # Prompt lineage: the exact agent prompt_version used to produce this
    # artifact (migration 0005). Ties output regressions to prompt text.
    prompt_version: Mapped[str] = mapped_column(
        String(16), default="1.0", server_default="1.0"
    )
    model: Mapped[str | None] = mapped_column(String(64), nullable=True)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    output: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    # Rendered artifact served back to the UI (e.g. /media/runs/.../video.mp4).
    artifact_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    run: Mapped["Run"] = relationship(back_populates="results")


# --- Upload state machine ---------------------------------------------------
# A publish to YouTube is the one pipeline side effect we cannot undo, so it
# gets its own durable record instead of living only in an AgentResult row.
# Two things make an AgentResult insufficient:
#   1. The worker can die *after* YouTube accepts the video but *before* the
#      AgentResult commit — on retry the agent would upload a second copy.
#   2. `resume_from="upload"` deliberately deletes the upload AgentResult row,
#      which would otherwise erase all memory that we already published.
# video_uploads survives both: it is written before the network call and is
# never deleted by a stage re-run (only by deleting the whole run).
UPLOAD_NOT_STARTED = "not_started"
UPLOAD_UPLOADING = "uploading"
UPLOAD_UPLOADED = "uploaded"
UPLOAD_PUBLISHED = "published"
UPLOAD_FAILED = "failed"

# States that mean "the video already exists on YouTube" — never upload again.
UPLOAD_TERMINAL_SUCCESS = frozenset({UPLOAD_UPLOADED, UPLOAD_PUBLISHED})


class VideoUpload(Base):
    """Durable, idempotent record of one logical publish.

    The identity of a publish is (run, exact video bytes), hashed into
    `idempotency_key`. Retrying the same run with the same rendered video
    resolves to this row and short-circuits; re-rendering produces different
    bytes, hence a different key, hence a legitimately separate upload.
    """

    __tablename__ = "video_uploads"
    __table_args__ = (
        # The idempotency boundary itself. Concurrent workers race to INSERT;
        # exactly one wins and the loser reads the winner's row.
        UniqueConstraint("idempotency_key", name="uq_video_uploads_idempotency"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id"), index=True)
    # sha256(run_id + video bytes) — see compute_idempotency_key().
    idempotency_key: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(String(20), default=UPLOAD_NOT_STARTED, index=True)

    # Identity of the artifact we published, so the UI can prove *which* file
    # is live and detect that the current render no longer matches.
    video_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    video_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # YouTube's side of the world.
    video_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    video_url: Mapped[str | None] = mapped_column(String(255), nullable=True)
    studio_url: Mapped[str | None] = mapped_column(String(255), nullable=True)
    privacy_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # Resumable session (the `Location` header). Persisted *before* any bytes
    # are sent so an interrupted upload resumes instead of creating a new video.
    session_url: Mapped[str | None] = mapped_column(Text, nullable=True)

    attempts: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now
    )
    uploaded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    run: Mapped["Run"] = relationship(back_populates="uploads")


class User(Base):
    """A browser user, provisioned by OAuth/OIDC sign-in (no passwords)."""

    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    # Provider-stable identity: "google" + the OIDC `sub` claim.
    provider: Mapped[str] = mapped_column(String(32), default="google")
    subject: Mapped[str] = mapped_column(String(128))
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    avatar_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    last_login_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    sessions: Mapped[list["UserSession"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    projects: Mapped[list["Project"]] = relationship(back_populates="owner")

    __table_args__ = (
        UniqueConstraint("provider", "subject", name="uq_users_provider_subject"),
    )


class UserSession(Base):
    """A DB-backed browser session; the cookie holds only the raw token."""

    __tablename__ = "user_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    # SHA-256 of the opaque cookie token — the raw value is never stored.
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    user: Mapped["User"] = relationship(back_populates="sessions")


class ApiKey(Base):
    __tablename__ = "api_keys"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(80))
    # SHA-256 hex digest of the raw key; the raw key itself is never stored.
    key_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    # Short display prefix (e.g. "cos_" + first 10 chars) so keys are identifiable.
    prefix: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
