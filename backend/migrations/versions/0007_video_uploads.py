"""video_uploads: durable, idempotent record of a YouTube publish

Publishing is the one irreversible pipeline side effect, so it needs state
that outlives both a worker crash and a stage re-run. Previously the only
evidence of an upload was the upload AgentResult row, which is (a) committed
*after* the network call succeeds and (b) deleted by resume_from="upload" —
either gap could cause the same video to be published twice.

The UNIQUE constraint on idempotency_key is the actual idempotency boundary:
concurrent workers race to INSERT, exactly one wins, and the loser reads the
winner's row instead of uploading.

Revision ID: 0007
Revises: 0006
Create Date: 2026-08-24

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "video_uploads",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("run_id", sa.String(length=36), nullable=False),
        sa.Column("idempotency_key", sa.String(length=64), nullable=False),
        sa.Column(
            "status",
            sa.String(length=20),
            server_default="not_started",
            nullable=False,
        ),
        sa.Column("video_path", sa.String(length=512), nullable=True),
        sa.Column("video_bytes", sa.Integer(), nullable=True),
        sa.Column("video_id", sa.String(length=32), nullable=True),
        sa.Column("video_url", sa.String(length=255), nullable=True),
        sa.Column("studio_url", sa.String(length=255), nullable=True),
        sa.Column("privacy_status", sa.String(length=20), nullable=True),
        sa.Column("session_url", sa.Text(), nullable=True),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["run_id"], ["runs.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("idempotency_key", name="uq_video_uploads_idempotency"),
    )
    op.create_index("ix_video_uploads_run_id", "video_uploads", ["run_id"], unique=False)
    op.create_index(
        "ix_video_uploads_idempotency_key", "video_uploads", ["idempotency_key"], unique=False
    )
    op.create_index("ix_video_uploads_status", "video_uploads", ["status"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_video_uploads_status", table_name="video_uploads")
    op.drop_index("ix_video_uploads_idempotency_key", table_name="video_uploads")
    op.drop_index("ix_video_uploads_run_id", table_name="video_uploads")
    op.drop_table("video_uploads")
