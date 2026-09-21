from datetime import UTC, datetime

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Query, Request
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.auth import (
    Principal,
    can_view_project,
    get_principal,
    require_principal,
    scope_project_query,
)
from app.config import get_settings
from app.db import get_db
from app.models import AgentResult, Project, Run
from app.pipeline.orchestrator import run_pipeline
from app.pipeline.queue import enqueue_run
from app.ratelimit import limiter
from app.schemas import (
    Paginated,
    ProjectCreate,
    ProjectDetail,
    ProjectOut,
    ProjectStats,
    RunOut,
)

router = APIRouter(prefix="/projects", tags=["projects"])

MAX_PAGE_SIZE = 100


def _visible_project(db: Session, project_id: str, principal: Principal) -> Project | None:
    """Fetch a live project this principal may see (ownership-scoped)."""
    project = (
        db.query(Project)
        .filter(Project.id == project_id, Project.deleted_at.is_(None))
        .first()
    )
    if project is None or not can_view_project(project, principal):
        return None
    return project


def _to_config(project: Project) -> dict:
    return {
        "name": project.name,
        "niche": project.niche,
        "length_minutes": project.length_minutes,
        "style": project.style,
        "audience": project.audience,
        "language": project.language,
        "upload_time": project.upload_time,
    }


async def _dispatch_run(run_id: str, config: dict, background_tasks: BackgroundTasks) -> bool:
    """Queue the run; fall back to in-process execution when the queue is down."""
    queued = await enqueue_run(run_id, config)
    if not queued:
        background_tasks.add_task(run_pipeline, run_id, config)
    return queued


@router.post("", response_model=ProjectOut, status_code=201)
@limiter.limit(lambda: get_settings().rate_limit_mutations)
def create_project(
    request: Request,
    payload: ProjectCreate,
    db: Session = Depends(get_db),
    principal: Principal = Depends(require_principal),
) -> Project:
    project = Project(**payload.model_dump())
    # Browser users own what they create; operator API keys create shared
    # (owner-less) projects visible to every identity.
    project.owner_id = principal.user_id
    db.add(project)
    db.commit()
    db.refresh(project)
    return project


@router.get("", response_model=Paginated[ProjectOut])
def list_projects(
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
    limit: int = Query(default=50, ge=1, le=MAX_PAGE_SIZE),
    offset: int = Query(default=0, ge=0),
) -> Paginated[ProjectOut]:
    base = scope_project_query(
        db.query(Project).filter(Project.deleted_at.is_(None)), principal
    )
    total = base.count()
    projects = (
        base.order_by(Project.created_at.desc()).limit(limit).offset(offset).all()
    )
    return Paginated[ProjectOut](
        items=projects, total=total, limit=limit, offset=offset
    )


@router.get("/{project_id}", response_model=ProjectDetail)
def get_project(
    project_id: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
) -> Project:
    project = _visible_project(db, project_id, principal)
    if project is None:
        raise HTTPException(status_code=404, detail="project not found")
    return project


@router.get("/{project_id}/runs", response_model=Paginated[RunOut])
def list_project_runs(    project_id: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
    limit: int = Query(default=50, ge=1, le=MAX_PAGE_SIZE),
    offset: int = Query(default=0, ge=0),
) -> Paginated[RunOut]:
    if _visible_project(db, project_id, principal) is None:
        raise HTTPException(status_code=404, detail="project not found")
    base = db.query(Run).filter(Run.project_id == project_id)
    total = base.count()
    runs = base.order_by(Run.created_at.desc()).limit(limit).offset(offset).all()
    return Paginated[RunOut](items=runs, total=total, limit=limit, offset=offset)


@router.get("/{project_id}/stats", response_model=ProjectStats)
def project_stats(
    project_id: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
) -> ProjectStats:
    """Rollups for the dashboard: run counts and token/cost totals."""
    if _visible_project(db, project_id, principal) is None:
        raise HTTPException(status_code=404, detail="project not found")

    runs = db.query(Run).filter(Run.project_id == project_id).all()
    token_totals = (
        db.query(
            func.coalesce(func.sum(AgentResult.input_tokens), 0),
            func.coalesce(func.sum(AgentResult.output_tokens), 0),
            func.coalesce(func.sum(AgentResult.cost_usd), 0.0),
        )
        .join(Run, Run.id == AgentResult.run_id)
        .filter(Run.project_id == project_id)
        .one()
    )
    return ProjectStats(
        project_id=project_id,
        runs=len(runs),
        completed_runs=sum(1 for r in runs if r.status == "completed"),
        failed_runs=sum(1 for r in runs if r.status == "failed"),
        cancelled_runs=sum(1 for r in runs if r.status == "cancelled"),
        total_input_tokens=int(token_totals[0]),
        total_output_tokens=int(token_totals[1]),
        total_cost_usd=round(float(token_totals[2]), 6),
        cost_budget_usd=get_settings().cost_budget_usd,
    )


@router.delete("/{project_id}", status_code=204)
def delete_project(
    project_id: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(require_principal),
) -> None:
    """Soft-delete a project: it and its runs disappear from listings."""
    project = _visible_project(db, project_id, principal)
    if project is None:
        raise HTTPException(status_code=404, detail="project not found")
    project.deleted_at = datetime.now(UTC)
    db.commit()


@router.post("/{project_id}/runs", response_model=RunOut, status_code=201)
@limiter.limit(lambda: get_settings().rate_limit_runs)
async def create_run(
    request: Request,
    project_id: str,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    principal: Principal = Depends(require_principal),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> Run:
    project = _visible_project(db, project_id, principal)
    if project is None:
        raise HTTPException(status_code=404, detail="project not found")

    if idempotency_key:
        existing = (
            db.query(Run)
            .filter(
                Run.project_id == project_id,
                Run.idempotency_key == idempotency_key,
            )
            .first()
        )
        if existing is not None:
            return existing

    run = Run(
        project_id=project_id,
        status="pending",
        idempotency_key=idempotency_key,
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    await _dispatch_run(run.id, _to_config(project), background_tasks)
    return run
