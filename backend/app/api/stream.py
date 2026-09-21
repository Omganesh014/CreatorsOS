"""Run event streaming: SSE + WebSocket.

Strategy (shared by both transports):
  1. Replay any events already persisted to Postgres (covers fast mock runs
     and reconnects), sending terminal run events if the run is done.
  2. Live mode: subscribe to Redis pub/sub channel ``run:{run_id}``.
  3. Fallback: if Redis is unavailable, poll Postgres until the run is terminal.

Neither transport ever raises to the caller.
"""

import asyncio
import json
import logging
from collections.abc import AsyncGenerator
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.api.runs import _visible_run
from app.auth import Principal, get_principal
from app.db import get_db, get_sessionmaker
from app.models import AgentResult, Run
from app.pipeline.orchestrator import TERMINAL
from app.pipeline.registry import AGENT_ORDER
from app.redis import get_redis

logger = logging.getLogger(__name__)

router = APIRouter(tags=["stream"])


def _key(event: dict[str, Any]) -> str:
    return f"{event['type']}:{event.get('agent')}:{event.get('timestamp')}"


async def _event_flow(run_id: str) -> AsyncGenerator[dict[str, Any], None]:
    """Yield run events (replay then live) until the run is terminal."""
    seen: set[str] = set()

    async def replay(emit_terminal: bool) -> tuple[bool, list[dict[str, Any]]]:
        """Collect persisted events not seen yet. Returns (terminal, new events)."""
        terminal = False
        pending: list[dict[str, Any]] = []
        with get_sessionmaker()() as session:
            run = session.get(Run, run_id)
            if run is None:
                return True, pending
            results = (
                session.query(AgentResult)
                .filter(AgentResult.run_id == run_id)
                .order_by(AgentResult.created_at.asc())
                .all()
            )
            results.sort(key=lambda r: AGENT_ORDER.index(r.agent))
            for result in results:
                if result.status == "failed":
                    event = {
                        "type": "agent_failed",
                        "run_id": run_id,
                        "agent": result.agent,
                        "status": "failed",
                        "error": result.error,
                        "output": None,
                        "timestamp": result.created_at.isoformat(),
                    }
                else:
                    event = {
                        "type": "agent_completed",
                        "run_id": run_id,
                        "agent": result.agent,
                        "status": "completed",
                        "error": None,
                        "output": result.output,
                        "timestamp": result.created_at.isoformat(),
                    }
                key = _key(event)
                if key not in seen:
                    seen.add(key)
                    pending.append(event)
            terminal = run.status in TERMINAL
            if terminal and emit_terminal:
                last_output = results[-1].output if results else None
                terminal_ts = (
                    run.completed_at.isoformat()
                    if run.completed_at is not None
                    else datetime.now(UTC).isoformat()
                )
                if run.status == "completed":
                    event = {
                        "type": "run_completed",
                        "run_id": run_id,
                        "agent": None,
                        "status": "completed",
                        "error": None,
                        "output": last_output,
                        "timestamp": terminal_ts,
                    }
                else:
                    event = {
                        "type": "run_failed",
                        "run_id": run_id,
                        "agent": None,
                        "status": run.status,
                        "error": run.error,
                        "output": None,
                        "timestamp": terminal_ts,
                    }
                key = _key(event)
                if key not in seen:
                    seen.add(key)
                    pending.append(event)
        return terminal, pending

    terminal, pending = await replay(True)
    for event in pending:
        yield event
    if terminal:
        return

    try:
        client = get_redis()
        if client is None:
            raise RuntimeError("redis unavailable")

        pubsub = client.pubsub()
        try:
            await asyncio.to_thread(pubsub.subscribe, f"run:{run_id}")
            while True:
                # pubsub.get_message is blocking and sync; run it in a worker
                # thread so this async handler never starves the event loop
                # (a stale/live stream must not stall other connections).
                message = await asyncio.to_thread(pubsub.get_message, timeout=1.0)
                if message and message["type"] == "message":
                    event = json.loads(message["data"])
                    key = _key(event)
                    if key in seen:
                        continue
                    seen.add(key)
                    yield event
                    if event["type"] in ("run_completed", "run_failed"):
                        return
        finally:
            await asyncio.to_thread(pubsub.close)
    except Exception as exc:  # noqa: BLE001
        logger.warning("redis stream unavailable for run %s (%s); polling DB", run_id, exc)

    while True:
        terminal, pending = await replay(True)
        for event in pending:
            yield event
        if terminal:
            return
        await asyncio.sleep(0.5)


def _sse(payload: dict[str, Any]) -> str:
    return f"data: {json.dumps(payload, default=str)}\n\n"


@router.get("/runs/{run_id}/events")
def run_events(
    run_id: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
) -> StreamingResponse:
    run = _visible_run(db, run_id, principal)
    if run is None:
        raise HTTPException(status_code=404, detail="run not found")
    return StreamingResponse(
        (_sse(event) async for event in _event_flow(run_id)),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.websocket("/runs/{run_id}/ws")
async def run_events_ws(websocket: WebSocket, run_id: str) -> None:
    """WebSocket transport for the live board (replaces EventSource for the UI)."""
    await websocket.accept()
    with get_sessionmaker()() as session:
        principal = get_principal(websocket, session)
        if _visible_run(session, run_id, principal) is None:
            await websocket.close(code=4404, reason="run not found")
            return
    try:
        async for event in _event_flow(run_id):
            await websocket.send_text(json.dumps(event, default=str))
        await websocket.close(code=1000, reason="stream finished")
    except WebSocketDisconnect:
        return
    except Exception as exc:  # noqa: BLE001
        logger.warning("ws stream failed for run %s: %s", run_id, exc)
        try:
            await websocket.close(code=1011, reason="internal error")
        except Exception:  # noqa: BLE001 - already disconnecting
            pass
