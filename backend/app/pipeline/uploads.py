"""Durable, idempotent state machine for publishing a video to YouTube.

Why this module exists
---------------------
Every other pipeline stage is safe to re-run: worst case you burn tokens and
overwrite a file. Publishing is different — it is an *irreversible side effect
on someone else's channel*. A retry that re-uploads leaves the creator with two
identical videos and no obvious way to know which one their audience saw.

Before this module there were two windows where exactly that could happen:

1. **The commit gap.** The orchestrator submits the upload agent, YouTube
   accepts the video, and only *then* is the ``AgentResult`` row committed. If
   the worker is killed (OOM, deploy, ARQ timeout) in between, the run's only
   record of the publish is gone, and the queue's retry uploads a second copy.
2. **Regenerate-from-stage.** ``resume_from="upload"`` deletes the upload
   ``AgentResult`` on purpose so the stage can run again — which also erases the
   memory that we already published.

The fix is to move the upload's identity *out* of the retryable result row and
into ``video_uploads``, written **before** the network call and never deleted by
a stage re-run.

The state machine
-----------------
``not_started -> uploading -> uploaded -> published``, with ``failed`` as a
retryable dead end. :func:`claim` is the only way in, and it answers one
question: *given what we durably know, what should this attempt do?*

* ``ALREADY_UPLOADED`` — the video exists on YouTube. Return the stored
  ``video_id``; do not touch the network.
* ``RESUME`` — a session was opened but never confirmed. Resume *that* session
  so YouTube either reports it already complete (handing back the original
  ``video_id``) or accepts the remaining bytes. Either way: one video.
* ``BUSY`` — another attempt claimed moments ago and has not yet published a
  session URL we could resume. Stand down; we would rather delay an upload than
  race one.
* ``UPLOAD`` — nothing exists yet; a fresh upload is safe.

Identity
--------
The idempotency boundary is ``sha256(run_id + video bytes)``, enforced by a
UNIQUE constraint. This is deliberately content-addressed:

* Retrying the same run with the same rendered MP4 collapses onto one row —
  no duplicate publish.
* Re-rendering (a real edit) changes the bytes, so it is a genuinely different
  publish and is allowed to upload separately.

Concurrency is handled by the database, not by a lock: racing workers both try
to INSERT, one wins, and the loser's ``IntegrityError`` is caught and turned
into a read of the winner's row.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import get_sessionmaker
from app.models import (
    UPLOAD_FAILED,
    UPLOAD_TERMINAL_SUCCESS,
    UPLOAD_UPLOADED,
    UPLOAD_UPLOADING,
    VideoUpload,
)

logger = logging.getLogger(__name__)

HASH_CHUNK_BYTES = 1024 * 1024

# How long an "uploading, no session yet" claim is assumed to be held by a live
# attempt. This window only covers the few milliseconds between claim() and
# initiate_resumable(); if it has been exceeded with still no session URL, the
# previous attempt is dead and taking over is safe (a session that never
# received bytes never became a video). Kept short because the cost of waiting
# is a delayed upload, while the cost of getting it wrong is a duplicate video.
CLAIM_LEASE_SECONDS = 60.0

# What claim() tells the caller to do.
ALREADY_UPLOADED = "already_uploaded"
RESUME = "resume"
UPLOAD = "upload"
BUSY = "busy"


@dataclass(frozen=True)
class UploadClaim:
    """A detached snapshot + verdict, safe to use after the session closes."""

    decision: str
    idempotency_key: str
    status: str
    attempts: int
    session_url: str | None = None
    video_id: str | None = None
    video_url: str | None = None
    studio_url: str | None = None
    privacy_status: str | None = None
    error: str | None = None

    @property
    def is_duplicate(self) -> bool:
        """True when this attempt must not upload because the video exists."""
        return self.decision == ALREADY_UPLOADED

    @property
    def may_upload(self) -> bool:
        """True when this attempt is cleared to talk to YouTube."""
        return self.decision in (UPLOAD, RESUME)


@dataclass(frozen=True)
class UploadRecord:
    """Read-only view of a run's upload state (for the API layer)."""

    run_id: str
    idempotency_key: str
    status: str
    attempts: int
    video_id: str | None
    video_url: str | None
    studio_url: str | None
    privacy_status: str | None
    video_bytes: int | None
    error: str | None
    has_session: bool
    created_at: str | None
    updated_at: str | None
    uploaded_at: str | None

    @property
    def published(self) -> bool:
        return self.status in UPLOAD_TERMINAL_SUCCESS


@contextmanager
def _session(db: Session | None = None) -> Iterator[Session]:
    """Own a short-lived session, or borrow a caller's without closing it."""
    if db is not None:
        yield db
        return
    own = get_sessionmaker()()
    try:
        yield own
    finally:
        own.close()


def compute_idempotency_key(run_id: str, video_path: Path | str) -> str:
    """Content-address this publish as ``sha256(run_id + size + bytes)``.

    Hashing the bytes (not just the path) is what makes a re-render count as a
    new publish while a retry of the same artifact collapses onto the existing
    upload. Reads in chunks so a multi-hundred-MB render never lands in memory.
    """
    path = Path(video_path)
    digest = hashlib.sha256()
    digest.update(f"{run_id}\0{path.stat().st_size}\0".encode())
    with path.open("rb") as fh:
        while chunk := fh.read(HASH_CHUNK_BYTES):
            digest.update(chunk)
    return digest.hexdigest()


def _fetch(db: Session, key: str) -> VideoUpload | None:
    return db.execute(
        select(VideoUpload).where(VideoUpload.idempotency_key == key)
    ).scalar_one_or_none()


def _within_lease(updated_at: datetime | None, lease_seconds: float) -> bool:
    """True when ``updated_at`` is recent enough that another attempt owns this.

    SQLite hands back naive datetimes, so normalise to UTC before comparing —
    otherwise this raises and a duplicate-prevention check becomes a crash.
    """
    if updated_at is None:  # pragma: no cover - column is NOT NULL
        return False
    stamp = updated_at if updated_at.tzinfo else updated_at.replace(tzinfo=UTC)
    return (datetime.now(UTC) - stamp).total_seconds() < lease_seconds


def _claim_from(row: VideoUpload, decision: str) -> UploadClaim:
    return UploadClaim(
        decision=decision,
        idempotency_key=row.idempotency_key,
        status=row.status,
        attempts=row.attempts,
        session_url=row.session_url,
        video_id=row.video_id,
        video_url=row.video_url,
        studio_url=row.studio_url,
        privacy_status=row.privacy_status,
        error=row.error,
    )


def claim(
    run_id: str,
    idempotency_key: str,
    *,
    video_path: Path | str | None = None,
    video_bytes: int | None = None,
    privacy_status: str | None = None,
    lease_seconds: float = CLAIM_LEASE_SECONDS,
    db: Session | None = None,
) -> UploadClaim:
    """Register intent to publish and decide what this attempt may do.

    Always commits before returning, so the intent survives a crash on the very
    next line. See the module docstring for the possible decisions.
    """
    with _session(db) as s:
        row = _fetch(s, idempotency_key)

        if row is None:
            row = VideoUpload(
                run_id=run_id,
                idempotency_key=idempotency_key,
                status=UPLOAD_UPLOADING,
                video_path=str(video_path) if video_path else None,
                video_bytes=video_bytes,
                privacy_status=privacy_status,
                attempts=1,
            )
            s.add(row)
            try:
                s.commit()
            except IntegrityError:
                # A concurrent worker claimed it first. The UNIQUE constraint is
                # the lock; fall through and read the winner's row.
                s.rollback()
                row = _fetch(s, idempotency_key)
                if row is None:  # pragma: no cover - violated for another reason
                    raise
            else:
                s.refresh(row)
                logger.info(
                    "upload: claimed fresh upload for run %s (key %s…)",
                    run_id,
                    idempotency_key[:12],
                )
                return _claim_from(row, UPLOAD)

        # An existing row: the durable memory that makes retries safe.
        if row.status in UPLOAD_TERMINAL_SUCCESS:
            logger.info(
                "upload: run %s already published as %s; skipping re-upload",
                run_id,
                row.video_id,
            )
            return _claim_from(row, ALREADY_UPLOADED)

        # Snapshot the *pre-update* state: committing below refreshes updated_at
        # and would otherwise destroy the evidence the lease check needs.
        prior_status = row.status
        prior_session = row.session_url
        prior_updated = row.updated_at

        row.attempts += 1
        row.status = UPLOAD_UPLOADING
        row.error = None
        if privacy_status:
            row.privacy_status = privacy_status
        s.commit()
        s.refresh(row)

        if prior_session:
            # Bytes may already be at YouTube with only the *response* lost.
            # Resuming the same session is what collapses that into one video —
            # and it stays safe even if another attempt is live, because a
            # session can only ever yield one video.
            logger.info(
                "upload: resuming interrupted session for run %s (attempt %d)",
                run_id,
                row.attempts,
            )
            return _claim_from(row, RESUME)

        if prior_status == UPLOAD_UPLOADING and _within_lease(prior_updated, lease_seconds):
            # Another attempt claimed moments ago and may be opening a session
            # right now. We cannot resume what we cannot see, and uploading
            # would risk a second video — so stand down.
            logger.warning(
                "upload: run %s is already being uploaded by another attempt; standing down",
                run_id,
            )
            return _claim_from(row, BUSY)

        # Either a prior attempt failed before opening a session, or it died
        # between initiate and record_session() and its lease has expired. A
        # session that never received bytes never becomes a video, so a fresh
        # upload is safe here.
        return _claim_from(row, UPLOAD)


def record_session(idempotency_key: str, session_url: str, *, db: Session | None = None) -> None:
    """Persist the resumable session URL *before* any bytes are sent."""
    with _session(db) as s:
        row = _fetch(s, idempotency_key)
        if row is None:  # pragma: no cover - claim() always precedes this
            logger.warning("upload: record_session for unknown key %s…", idempotency_key[:12])
            return
        row.session_url = session_url
        row.status = UPLOAD_UPLOADING
        s.commit()


def mark_uploaded(
    idempotency_key: str,
    *,
    video_id: str,
    video_url: str | None = None,
    studio_url: str | None = None,
    privacy_status: str | None = None,
    db: Session | None = None,
) -> None:
    """Record the successful publish. Idempotent: a re-mark keeps the first id."""
    with _session(db) as s:
        row = _fetch(s, idempotency_key)
        if row is None:  # pragma: no cover
            logger.warning("upload: mark_uploaded for unknown key %s…", idempotency_key[:12])
            return
        if row.status in UPLOAD_TERMINAL_SUCCESS and row.video_id and row.video_id != video_id:
            # Should be impossible; loudly refuse to overwrite the first publish.
            logger.error(
                "upload: refusing to overwrite video_id %s with %s for key %s…",
                row.video_id,
                video_id,
                idempotency_key[:12],
            )
            return
        row.status = UPLOAD_UPLOADED
        row.video_id = video_id
        row.video_url = video_url
        row.studio_url = studio_url
        if privacy_status:
            row.privacy_status = privacy_status
        row.error = None
        row.uploaded_at = datetime.now(UTC)
        s.commit()


def mark_failed(idempotency_key: str, error: str, *, db: Session | None = None) -> None:
    """Record a failed attempt, leaving the row retryable.

    A row that already reached YouTube is never demoted — a thumbnail error or a
    late crash must not make a published video look unpublished (and so eligible
    for re-upload).
    """
    with _session(db) as s:
        row = _fetch(s, idempotency_key)
        if row is None:  # pragma: no cover
            return
        if row.status in UPLOAD_TERMINAL_SUCCESS:
            logger.warning(
                "upload: attempt errored after publishing %s; keeping uploaded state (%s)",
                row.video_id,
                error[:200],
            )
            return
        row.status = UPLOAD_FAILED
        row.error = error[:2000]
        s.commit()


def _to_record(row: VideoUpload) -> UploadRecord:
    return UploadRecord(
        run_id=row.run_id,
        idempotency_key=row.idempotency_key,
        status=row.status,
        attempts=row.attempts,
        video_id=row.video_id,
        video_url=row.video_url,
        studio_url=row.studio_url,
        privacy_status=row.privacy_status,
        video_bytes=row.video_bytes,
        error=row.error,
        has_session=bool(row.session_url),
        created_at=row.created_at.isoformat() if row.created_at else None,
        updated_at=row.updated_at.isoformat() if row.updated_at else None,
        uploaded_at=row.uploaded_at.isoformat() if row.uploaded_at else None,
    )


def get_for_run(run_id: str, *, db: Session | None = None) -> UploadRecord | None:
    """The run's most relevant upload: a published one if any, else the newest.

    A run can accumulate several rows if it was re-rendered, but at most one may
    be published — that is the one the creator cares about.
    """
    with _session(db) as s:
        rows = list(
            s.execute(
                select(VideoUpload)
                .where(VideoUpload.run_id == run_id)
                .order_by(VideoUpload.created_at.desc())
            ).scalars()
        )
        if not rows:
            return None
        for row in rows:
            if row.status in UPLOAD_TERMINAL_SUCCESS:
                return _to_record(row)
        return _to_record(rows[0])


def list_for_run(run_id: str, *, db: Session | None = None) -> list[UploadRecord]:
    """Every upload attempt for a run, newest first."""
    with _session(db) as s:
        rows = s.execute(
            select(VideoUpload)
            .where(VideoUpload.run_id == run_id)
            .order_by(VideoUpload.created_at.desc())
        ).scalars()
        return [_to_record(r) for r in rows]
