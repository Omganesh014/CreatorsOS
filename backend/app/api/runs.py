import json
from datetime import UTC, datetime

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.api.projects import _to_config
from app.config import get_settings
from app.db import get_db
from app.models import AgentResult, Project, Run
from app.pipeline.manifest import manifest_path, manifest_url
from app.pipeline.orchestrator import TERMINAL, run_pipeline
from app.pipeline.queue import enqueue_run
from app.pipeline.registry import AGENT_ORDER
from app.ratelimit import limiter
from app.schemas import AgentResultOut, RunDetail, RunOut
from app.security import require_api_key

router = APIRouter(prefix="/runs", tags=["runs"])


async def _dispatch(run_id: str, config: dict, background_tasks: BackgroundTasks) -> None:
    queued = await enqueue_run(run_id, config)
    if not queued:
        background_tasks.add_task(run_pipeline, run_id, config)


@router.get("/{run_id}", response_model=RunDetail)
def get_run(run_id: str, db: Session = Depends(get_db)) -> RunDetail:
    run = db.get(Run, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="run not found")
    rows = (
        db.query(AgentResult)
        .filter(AgentResult.run_id == run_id)
        .order_by(AgentResult.created_at.asc())
        .all()
    )
    rows.sort(key=lambda r: AGENT_ORDER.index(r.agent))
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
def get_manifest(run_id: str) -> dict:
    """The run's honest bill of materials (providers, mode, specs, cost).

    Reads ``<media_dir>/runs/<run_id>/manifest.json``, written when the run
    completes; 404 before that (or when the write failed)."""
    path = manifest_path(run_id)
    if not path.exists():
        raise HTTPException(status_code=404, detail="manifest not ready")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        raise HTTPException(status_code=500, detail="manifest unreadable") from None


@router.post("/{run_id}/rerun", response_model=RunOut, status_code=201)
@limiter.limit(lambda: get_settings().rate_limit_mutations)
async def rerun_run(
    request: Request,
    run_id: str,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    _key: object = Depends(require_api_key),
) -> Run:
    """Create a new version of a run (child run) and enqueue it."""
    parent = db.get(Run, run_id)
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
    _key: object = Depends(require_api_key),
) -> Run:
    """Regenerate one agent in place: drop its result and everything after,
    then resume the run from that agent."""
    run = db.get(Run, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="run not found")
    if agent not in AGENT_ORDER:
        raise HTTPException(status_code=422, detail=f"unknown agent {agent!r}")
    if run.status == "running":
        raise HTTPException(status_code=409, detail="run is still running")
    if run.status not in ("failed", "cancelled"):
        raise HTTPException(status_code=409, detail="run is not failed; nothing to retry")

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
    _key: object = Depends(require_api_key),
) -> Run:
    """Request cancellation: the orchestrator stops between agents."""
    run = db.get(Run, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="run not found")
    if run.status in TERMINAL:
        return run
    if run.status == "pending":
        run.status = "cancelled"
        run.completed_at = datetime.now(UTC)
        return run
    run.cancel_requested = True
    db.commit()
    return run
