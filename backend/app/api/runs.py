import json
from datetime import UTC, datetime

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.api.projects import _to_config
from app.auth import Principal, can_view_project, get_principal, require_principal
from app.config import get_settings
from app.db import get_db
from app.models import AgentResult, Project, Run
from app.pipeline import uploads
from app.pipeline.events import publish_run_event
from app.pipeline.manifest import manifest_path, manifest_url
from app.pipeline.orchestrator import TERMINAL, _event, run_pipeline
from app.pipeline.queue import enqueue_run
from app.pipeline.registry import AGENT_ORDER
from app.ratelimit import limiter
from app.schemas import AgentResultOut, RunDetail, RunOut, UploadRecordOut

router = APIRouter(prefix="/runs", tags=["runs"])


def _visible_run(db: Session, run_id: str, principal: Principal) -> Run | None:
    """Fetch a run whose project this principal may see (ownership-scoped)."""
    run = db.get(Run, run_id)
    if run is None:
        return None
    project = db.get(Project, run.project_id)
    if project is None or not can_view_project(project, principal):
        return None
    return run


async def _dispatch(run_id: str, config: dict, background_tasks: BackgroundTasks) -> None:
    queued = await enqueue_run(run_id, config)
    if not queued:
        background_tasks.add_task(run_pipeline, run_id, config)


@router.get("/{run_id}", response_model=RunDetail)
def get_run(
    run_id: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
) -> RunDetail:
    run = _visible_run(db, run_id, principal)
    if run is None:
        raise HTTPException(status_code=404, detail="run not found")
    rows = (
        db.query(AgentResult)
        .filter(AgentResult.run_id == run_id)
        .order_by(AgentResult.created_at.asc())
        .all()
    )
    # A resumed run may hold both a failed attempt and a later completed row
    # for the same agent (the orchestrator keeps failed rows so the circuit
    # breaker can accumulate). Collapse to one authoritative row per agent for
    # display and cost totals: prefer a completed row, else the most recent.
    by_agent: dict[str, AgentResult] = {}
    for r in rows:  # ordered by created_at asc, so later rows are newer
        prev = by_agent.get(r.agent)
        if prev is not None and prev.status == "completed" and r.status != "completed":
            continue
        by_agent[r.agent] = r
    rows = sorted(by_agent.values(), key=lambda r: AGENT_ORDER.index(r.agent))
    run_out = RunOut.model_validate(run).model_dump()
    return RunDetail(
        **run_out,
        results=[AgentResultOut.model_validate(r) for r in rows],
        total_cost_usd=round(sum(r.cost_usd for r in rows), 6),
        total_input_tokens=sum(r.input_tokens for r in rows),
        total_output_tokens=sum(r.output_tokens for r in rows),
        manifest_url=manifest_url(run_id),
    )


@router.get("/{run_id}/manifest")
def get_manifest(
    run_id: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
) -> dict:
    """The run's honest bill of materials (providers, mode, specs, cost).

    Reads ``<media_dir>/runs/<run_id>/manifest.json``, written when the run
    completes; 404 before that (or when the write failed)."""
    if _visible_run(db, run_id, principal) is None:
        raise HTTPException(status_code=404, detail="run not found")
    path = manifest_path(run_id)
    if not path.exists():
        raise HTTPException(status_code=404, detail="manifest not ready")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        raise HTTPException(status_code=500, detail="manifest unreadable") from None


@router.get("/{run_id}/upload", response_model=UploadRecordOut)
def get_upload(
    run_id: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
) -> UploadRecordOut:
    """Durable publish state for this run — survives crashes and stage re-runs.

    Read this (not the upload AgentResult) to answer "is my video live?". 404
    means no upload has ever been attempted for this run; a ``published`` record
    means the video exists on YouTube and no retry can create a second copy.
    """
    if _visible_run(db, run_id, principal) is None:
        raise HTTPException(status_code=404, detail="run not found")
    record = uploads.get_for_run(run_id, db=db)
    if record is None:
        raise HTTPException(status_code=404, detail="no upload attempted for this run")
    return UploadRecordOut(
        run_id=record.run_id,
        status=record.status,  # type: ignore[arg-type]
        published=record.published,
        attempts=record.attempts,
        video_id=record.video_id,
        video_url=record.video_url,
        studio_url=record.studio_url,
        privacy_status=record.privacy_status,
        video_bytes=record.video_bytes,
        error=record.error,
        has_session=record.has_session,
        idempotency_key=record.idempotency_key,
        created_at=record.created_at,
        updated_at=record.updated_at,
        uploaded_at=record.uploaded_at,
    )


@router.post("/{run_id}/rerun", response_model=RunOut, status_code=201)
@limiter.limit(lambda: get_settings().rate_limit_mutations)
async def rerun_run(
    request: Request,
    run_id: str,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    principal: Principal = Depends(require_principal),
) -> Run:
    """Create a new version of a run (child run) and enqueue it."""
    parent = _visible_run(db, run_id, principal)
    if parent is None:
        raise HTTPException(status_code=404, detail="run not found")
    project = db.get(Project, parent.project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="project not found")

    child = Run(
        project_id=parent.project_id,
        status="pending",
        parent_run_id=parent.id,
        version=parent.version + 1,
    )
    db.add(child)
    db.commit()
    db.refresh(child)
    await _dispatch(child.id, _to_config(project), background_tasks)
    return child


@router.post("/{run_id}/agents/{agent}/retry", response_model=RunOut)
@limiter.limit(lambda: get_settings().rate_limit_mutations)
async def retry_agent(
    request: Request,
    run_id: str,
    agent: str,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    principal: Principal = Depends(require_principal),
) -> Run:
    """Regenerate one stage in place: drop its result and everything after,
    then resume the run from that agent.

    Works on a **failed/cancelled** run (recover from where it broke) *and* on
    a **completed** run (human-in-the-loop: "I don't like the script — redo
    from there"). Regenerating from an early stage re-runs every later stage,
    including upload if it is enabled — same reach as a full rerun. A run that
    is still ``pending``/``running`` is rejected (nothing to resume yet).

    **Publishing safety.** This endpoint can never cause a duplicate YouTube
    video. The idempotency boundary sits *below* both dispatch paths (ARQ worker
    and the in-process BackgroundTasks fallback) in
    :mod:`app.pipeline.uploads`, so retrying ``upload`` on a run that already
    published re-runs the stage but returns the existing ``video_id`` without
    touching the network — which is what lets a run that crashed *after* a
    successful publish still be driven to a consistent completed state.

    Retrying an *earlier* stage re-renders the video, producing different bytes
    and therefore a legitimately new publish. That is intentional (it is an
    edit, not a retry) but it does not retract the previous video — check
    ``GET /runs/{run_id}/upload`` first if that matters."""
    run = _visible_run(db, run_id, principal)
    if run is None:
        raise HTTPException(status_code=404, detail="run not found")
    if agent not in AGENT_ORDER:
        raise HTTPException(status_code=422, detail=f"unknown agent {agent!r}")
    if run.status in ("pending", "running"):
        raise HTTPException(
            status_code=409,
            detail="run is still in progress; cancel it before regenerating a stage",
        )

    project = db.get(Project, run.project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="project not found")

    run.status = "pending"
    run.error = None
    db.commit()
    queued = await enqueue_run(run.id, _to_config(project), resume_from=agent)
    if not queued:
        background_tasks.add_task(run_pipeline, run.id, _to_config(project), resume_from=agent)
    return run


@router.post("/{run_id}/cancel", response_model=RunOut)
@limiter.limit(lambda: get_settings().rate_limit_mutations)
def cancel_run(
    request: Request,
    run_id: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(require_principal),
) -> Run:
    """Request cancellation: the orchestrator stops between agents."""
    run = _visible_run(db, run_id, principal)
    if run is None:
        raise HTTPException(status_code=404, detail="run not found")
    if run.status in TERMINAL:
        return run
    if run.status == "pending":
        # A pending run has not been picked up yet: cancel it outright. This
        # MUST be committed — the queued worker checks the persisted status
        # and will otherwise execute a run the API already reported cancelled.
        run.status = "cancelled"
        run.completed_at = datetime.now(UTC)
        db.commit()
        publish_run_event(
            run.id,
            _event(run.id, "run_failed", status="cancelled", error="cancelled"),
        )
        return run
    run.cancel_requested = True
    db.commit()
    return run
