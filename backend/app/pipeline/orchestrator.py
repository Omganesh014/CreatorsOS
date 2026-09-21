"""Pipeline orchestrator: state machine over the 14 agents.

Each run is reduced to an explicit state: seed context from already-persisted
results, run any agent that lacks a `completed` result, gate each stage behind
a timeout, and stop early on cancellation or repeated failures. Runs are
idempotent and resumable, so queue retries and single-agent re-runs are cheap.
"""

import logging
import sys
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from datetime import UTC, datetime
from typing import Any

from app.config import get_settings
from app.db import get_sessionmaker
from app.models import AgentResult, Run
from app.observability import run_id_var, sentry_tag
from app.pipeline.base import CONTRACT_VERSION, AgentContractError, validate_output
from app.pipeline.cache import cache_get, cache_set
from app.pipeline.events import publish_run_event
from app.pipeline.llm import cost_usd
from app.pipeline.registry import AGENT_ORDER, RENDER_STAGES, get_agent

logger = logging.getLogger(__name__)

TERMINAL = ("completed", "failed", "cancelled")
TIMEOUT_MSG = "aborted: agent timed out"
CONTENT_POLICY_MSG = "blocked: quality approval required (approved=false)"


class RunPipelineError(RuntimeError):
    """Raised after a terminal failure so the queue may retry a resumable run."""


def _event(
    run_id: str,
    event_type: str,
    agent: str | None = None,
    status: str = "running",
    error: str | None = None,
    output: dict[str, Any] | None = None,
    progress: float | None = None,
) -> dict[str, Any]:
    event = {
        "type": event_type,
        "run_id": run_id,
        "agent": agent,
        "status": status,
        "error": error,
        "output": output,
        "timestamp": datetime.now(UTC).isoformat(),
    }
    if progress is not None:
        event["progress"] = progress
    return event


def _agent_index(name: str) -> int:
    return AGENT_ORDER.index(name)


def _artifact_url(name: str, output: dict[str, Any]) -> str | None:
    """Render-stage outputs carry the artifact URL; nothing else does."""
    if name not in RENDER_STAGES or not isinstance(output, dict):
        return None
    for key in ("video_url", "audio_url", "image_url"):
        value = output.get(key)
        if isinstance(value, str) and value:
            return value
    return None


def _mark_failed(
    db: Any,
    run: Run,
    name: str,
    exc: Exception,
    agent_version: int,
) -> None:
    db.add(
        AgentResult(
            run_id=run.id,
            agent=name,
            status="failed",
            contract_version=agent_version,
            prompt_version=get_agent(name).prompt_version,
            error=str(exc),
        )
    )
    run.status = "failed"
    run.error = str(exc)
    run.completed_at = datetime.now(UTC)
    db.commit()
    publish_run_event(
        run.id, _event(run.id, "agent_failed", agent=name, status="failed", error=str(exc))
    )
    publish_run_event(run.id, _event(run.id, "run_failed", status="failed", error=str(exc)))
    logger.error("pipeline %s failed at %s: %s", run.id, name, exc)


def _fail_run(
    db: Any,
    run: Run,
    reason: str,
    *,
    agent: str | None = None,
) -> None:
    """Terminally fail a run without an agent error (policy/budget stops).

    Does not raise ``RunPipelineError``: a retry would only re-consume
    budget or re-trigger the same policy decision.
    """
    if agent is not None:
        db.add(
            AgentResult(
                run_id=run.id,
                agent=agent,
                status="failed",
                contract_version=CONTRACT_VERSION,
                prompt_version=get_agent(agent).prompt_version,
                error=reason,
            )
        )
    run.status = "failed"
    run.error = reason
    run.completed_at = datetime.now(UTC)
    db.commit()
    if agent is not None:
        publish_run_event(
            run.id,
            _event(run.id, "agent_failed", agent=agent, status="failed", error=reason),
        )
    publish_run_event(run.id, _event(run.id, "run_failed", status="failed", error=reason))
    logger.info("run %s stopped: %s", run.id, reason)


def _run_cost(db: Any, run_id: str) -> float:
    total = (
        db.query(AgentResult)
        .filter(AgentResult.run_id == run_id, AgentResult.status == "completed")
        .all()
    )
    return sum(r.cost_usd for r in total)


def run_pipeline(
    run_id: str,
    project_config: dict[str, Any],
    *,
    resume_from: str | None = None,
) -> None:
    """Execute (or resume) a run. May raise ``RunPipelineError`` on failure
    so the queue can retry; callers with no queue ignore the exception."""
    token = run_id_var.set(run_id)
    sentry_tag("run_id", run_id)
    settings = get_settings()
    from app.metrics import AGENT_DURATION, AGENTS, CACHE_HITS, RUN_DURATION, RUNS
    from app.otel import span_error, start_span

    run_started_at = time.monotonic()
    run_span = start_span("run_pipeline", run_id=run_id, resume_from=resume_from)
    db = get_sessionmaker()()
    executor: ThreadPoolExecutor | None = None
    run: Run | None = None
    try:
        run = db.get(Run, run_id)
        if run is None:
            logger.error("run %s not found; pipeline aborted", run_id)
            return
        if run.status in ("completed", "cancelled"):
            return

        results = (
            db.query(AgentResult)
            .filter(AgentResult.run_id == run_id)
            .order_by(AgentResult.created_at.asc())
            .all()
        )

        # Circuit breaker: count *unresolved* failures — an agent's most
        # recent attempt is still "failed" (no later success). A transient
        # failure that was retried successfully does not count, while a
        # stage that keeps failing accumulates across queue retries and
        # eventually trips the breaker. (Counting every historical failed
        # row instead would stop healthy runs after a few recovered blips.)
        latest_status_by_agent: dict[str, str] = {}
        for r in results:  # ordered by created_at asc, so later rows win
            latest_status_by_agent[r.agent] = r.status
        consecutive_failures = sum(
            1 for status in latest_status_by_agent.values() if status == "failed"
        )
        if consecutive_failures >= settings.circuit_breaker_threshold:
            run.status = "failed"
            run.error = (
                f"circuit open: agent failed {consecutive_failures} times in a row; "
                "no further attempts"
            )
            run.completed_at = datetime.now(UTC)
            db.commit()
            publish_run_event(
                run.id, _event(run.id, "run_failed", status="failed", error=run.error)
            )
            logger.warning("circuit open for run %s", run_id)
            return

        context: dict[str, Any] = {
            r.agent: r.output for r in results if r.status == "completed" and r.output
        }

        if resume_from is not None:
            # Single-agent re-run: drop that agent's result and everything after it.
            start_index = _agent_index(resume_from)
            for r in results:
                if _agent_index(r.agent) >= start_index:
                    db.delete(r)
            db.commit()
            context = {
                a: o for a, o in context.items() if _agent_index(a) < start_index
            }
        else:
            # Checkpoint/resume (automatic queue retry): resume at the FIRST
            # stage that has not completed yet, so already-completed stages are
            # skipped (their outputs seed `context`) instead of being re-run.
            # Failed-attempt rows are intentionally left in place so the circuit
            # breaker can accumulate across queue retries; the single-agent
            # `resume_from` path above is the one that clears rows. get_run()
            # dedupes rows per agent for display.
            completed = {
                _agent_index(r.agent)
                for r in results
                if r.status == "completed"
            }
            start_index = 0
            while start_index < len(AGENT_ORDER) and start_index in completed:
                start_index += 1
            if start_index >= len(AGENT_ORDER):
                return  # everything completed already

        run.status = "running"
        run.completed_at = None
        run.error = None
        run.cancel_requested = False
        db.commit()
        publish_run_event(run.id, _event(run.id, "run_started", status="running"))

        llm = None
        if not settings.mock:
            from app.pipeline.llm import LLM

            if hasattr(LLM, "create_from_settings"):
                llm = LLM.create_from_settings(settings)
            else:
                llm = LLM(
                    settings.gemini_api_key,
                    settings.gemini_model,
                    strong_model=settings.gemini_model_strong,
                )

        executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="agent")
        for name in AGENT_ORDER[start_index:]:
            if run.cancel_requested:
                run.status = "cancelled"
                run.completed_at = datetime.now(UTC)
                db.commit()
                publish_run_event(
                    run.id, _event(run.id, "run_failed", status="cancelled", error="cancelled")
                )
                logger.info("run %s cancelled before %s", run_id, name)
                return

            publish_run_event(run.id, _event(run.id, "agent_started", agent=name))
            agent = get_agent(name)
            # Inject the run's LLM client (None in mock mode). Without this the
            # LLM-backed stages hit ``base.real()`` with ``self.llm is None`` and
            # raise "has no LLM client in real mode" — i.e. real mode dies at the
            # first agent. Render-stage agents ignore it (they override real()).
            agent.llm = llm
            # Per-run context for render-stage agents: where to write artifacts
            # and a live progress callback that streams to the board.
            agent.run_id = run_id
            agent.media_dir = settings.media_dir
            agent.on_progress = (
                lambda pct, _name=name: (
                    publish_run_event(
                        run_id,
                        _event(
                            run_id, "agent_progress", agent=_name, progress=pct
                        ),
                    )
                    if _name in RENDER_STAGES
                    else None
                )
            )
            windowed = agent.window_context(context)
            agent_started_at = time.monotonic()
            agent_span = start_span(f"agent.{name}", run_id=run_id, agent=name)

            # Result cache: identical input windows may reuse a previous
            # result at zero token cost. Reads apply in mock mode too
            # (outputs are deterministic there); writes are real-mode only
            # so mock outputs never poison the cache. Render-stage agents
            # are never cached: their outputs are run-specific file paths.
            if settings.result_cache_enabled and name not in RENDER_STAGES:
                try:
                    cached = cache_get(name, project_config, windowed)
                except Exception as exc:  # noqa: BLE001
                    logger.warning("cache lookup failed for %s: %s", name, exc)
                    cached = None
                if cached is not None:
                    output = validate_output(name, cached)
                    context[name] = output
                    db.add(
                        AgentResult(
                            run_id=run_id,
                            agent=name,
                            status="completed",
                            contract_version=agent.contract_version,
                            prompt_version=agent.prompt_version,
                            output=output,
                        )
                    )
                    db.commit()
                    publish_run_event(
                        run_id,
                        _event(
                            run_id,
                            "agent_completed",
                            agent=name,
                            status="completed",
                            output=output,
                        ),
                    )
                    logger.info("run %s agent %s served from result cache", run_id, name)
                    agent_span.set_attribute("cache", "hit")
                    agent_span.end()
                    AGENT_DURATION.labels(agent=name).observe(time.monotonic() - agent_started_at)
                    AGENTS.labels(agent=name, status="completed").inc()
                    CACHE_HITS.labels(kind="agent").inc()
                    if settings.mock and settings.mock_delay_ms > 0:
                        time.sleep(settings.mock_delay_ms / 1000)
                    continue

            # Reset usage first so a non-LLM stage (render stages, upload) is
            # never attributed the previous LLM agent's tokens: they don't call
            # ``llm.json``, so a stale ``last_usage`` would otherwise be counted
            # again under their name.
            if llm is not None:
                llm.last_usage = None
            try:
                future = executor.submit(
                    agent.real if (llm is not None or name in RENDER_STAGES) else agent.mock,
                    project_config,
                    context,
                )
                try:
                    output = future.result(timeout=settings.agent_timeout_s)
                except TimeoutError:
                    raise AgentContractError(TIMEOUT_MSG) from None

                output = validate_output(name, output)
                context[name] = output
                AGENT_DURATION.labels(agent=name).observe(time.monotonic() - agent_started_at)
                AGENTS.labels(agent=name, status="completed").inc()

                if llm is not None and name not in RENDER_STAGES:
                    cache_set(name, project_config, windowed, output)

                usage = getattr(llm, "last_usage", None) if llm is not None else None
                input_tokens = int(getattr(usage, "prompt_token_count", 0) or 0)
                output_tokens = int(getattr(usage, "candidates_token_count", 0) or 0)

                model_used = llm.model_for(agent.model_tier) if llm is not None else None
                artifact_url = _artifact_url(name, output)

                db.add(
                    AgentResult(
                        run_id=run_id,
                        agent=name,
                        status="completed",
                        contract_version=agent.contract_version,
                        prompt_version=agent.prompt_version,
                        model=model_used,
                        input_tokens=input_tokens,
                        output_tokens=output_tokens,
                        cost_usd=cost_usd(input_tokens, output_tokens),
                        artifact_url=artifact_url,
                        output=output,
                    )
                )
                db.commit()
                publish_run_event(
                    run_id,
                    _event(
                        run_id,
                        "agent_completed",
                        agent=name,
                        status="completed",
                        output=output,
                    ),
                )
                agent_span.set_attribute("cache", "miss")
                agent_span.end()
            except AgentContractError as exc:
                AGENTS.labels(agent=name, status="failed").inc()
                span_error(agent_span, exc)
                agent_span.end()
                _mark_failed(db, run, name, exc, agent.contract_version)
                raise RunPipelineError(str(exc)) from exc
            except Exception as exc:  # noqa: BLE001 - any failure records and signals retry
                AGENTS.labels(agent=name, status="failed").inc()
                span_error(agent_span, exc)
                agent_span.end()
                _mark_failed(db, run, name, exc, agent.contract_version)
                raise RunPipelineError(str(exc)) from exc

            # Cost budget: stop before the run spends more than COST_BUDGET_USD.
            spent = _run_cost(db, run_id)
            if spent > settings.cost_budget_usd:
                _fail_run(
                    db,
                    run,
                    f"cost budget exceeded: ${spent:.4f} > ${settings.cost_budget_usd:.2f}",
                )
                return

            # Content-policy gate: a rejected quality review blocks upload.
            if (
                name == "quality"
                and isinstance(output, dict)
                and output.get("approved") is False
            ):
                _fail_run(
                    db,
                    run,
                    CONTENT_POLICY_MSG,
                    agent="upload",
                )
                logger.info("run %s rejected by content policy", run_id)
                return

            if settings.mock and settings.mock_delay_ms > 0:
                time.sleep(settings.mock_delay_ms / 1000)

        run.status = "completed"
        run.completed_at = datetime.now(UTC)
        db.commit()
        # Honest bill of materials: provider map, mode, specs, cost, and any
        # real-mode degradation — written next to the artifacts.
        try:
            from app.pipeline.manifest import write_manifest

            final_results = (
                db.query(AgentResult)
                .filter(AgentResult.run_id == run_id)
                .order_by(AgentResult.created_at.asc())
                .all()
            )
            write_manifest(
                run_id,
                [
                    {
                        "agent": r.agent,
                        "status": r.status,
                        "model": r.model,
                        "cost_usd": r.cost_usd,
                        "output": r.output,
                    }
                    for r in final_results
                ],
            )
        except Exception:  # noqa: BLE001 - bookkeeping never fails a run
            logger.exception("run %s: manifest write failed", run_id)
        publish_run_event(
            run_id,
            _event(
                run_id,
                "run_completed",
                status="completed",
                output=context.get("upload"),
            ),
        )
    except RunPipelineError:
        span_error(run_span, sys.exc_info()[1] or RuntimeError("run failed"))
        raise
    except Exception as exc:  # noqa: BLE001
        logger.exception("unexpected pipeline failure for run %s", run_id)
        span_error(run_span, exc)
        raise RunPipelineError(str(exc)) from exc
    finally:
        if run is not None and run.status in ("completed", "failed", "cancelled"):
            RUNS.labels(status=run.status).inc()
            RUN_DURATION.observe(time.monotonic() - run_started_at)
        run_span.end()
        run_id_var.reset(token)
        if executor is not None:
            executor.shutdown(wait=False, cancel_futures=True)
        db.close()
