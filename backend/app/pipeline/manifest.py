"""Per-run manifest: what the run actually produced, with which providers.

Written by the orchestrator when a run completes, as
``<media_dir>/runs/<run_id>/manifest.json`` and exposed to the UI at
``/runs/{run_id}/manifest`` (and via ``RunDetail.manifest_url``).

The manifest is the *honest* bill of materials: it records the mode
("premium" when any paid provider was used, else "free"), the full provider
map per stage, the final video specs, the captions artifact, and the
estimated cost summed from the per-agent results — so the run card can show
"$0.00 · edge-tts · Pexels · 1280×720" without hiding what actually ran.
"""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.config import get_settings

MANIFEST_FILENAME = "manifest.json"

# Paid providers that flip a run into "premium" mode.
PAID_PROVIDERS = {"gemini", "elevenlabs", "pexels", "d-id", "heygen", "avatar", "youtube"}


def _provider_for(agent: str, output: dict[str, Any]) -> str:
    """The provider a completed agent actually used (from its output)."""
    if agent == "tts":
        return output.get("source") or "unknown"
    if agent == "footage":
        sources = {c.get("source") for c in output.get("clips", []) if isinstance(c, dict)}
        if not sources:
            return "unknown"
        if sources == {"avatar"}:
            return "avatar"
        return "pexels" if sources == {"pexels"} else "generated"
    if agent == "thumbnail":
        return output.get("source") or "concept"
    if agent == "render":
        return "ffmpeg"
    if agent == "upload":
        return "youtube" if output.get("status") == "uploaded" else "n/a"
    return "n/a"


def build_manifest(
    run_id: str,
    results: list[dict[str, Any]],
) -> dict[str, Any]:
    """Compose the manifest from the run's completed agent results.

    ``results`` is the list of AgentResult rows (serialized) for the run;
    providers come from their outputs, estimated cost from ``cost_usd``
    sums, and video specs from the render output.
    """
    completed = [r for r in results if r.get("status") == "completed"]
    outputs = {r["agent"]: (r.get("output") or {}) for r in completed}

    providers: dict[str, str] = {}
    for name in ("llm", "research", "tts", "footage", "render", "thumbnail", "upload"):
        if name == "llm":
            models = {r.get("model") for r in completed if r.get("model")}
            providers["llm"] = next(iter(models), "mock") if models else "mock"
        elif name == "research":
            providers["research"] = "gemini" if any(r.get("model") for r in completed) else "mock"
        else:
            providers[name] = (
                _provider_for(name, outputs.get(name, {})) if name in outputs else "n/a"
            )

    estimated_cost = round(
        sum(float(r.get("cost_usd") or 0.0) for r in completed), 6
    )

    render = outputs.get("render") or {}
    video_specs: dict[str, Any] = {
        "width": render.get("width"),
        "height": render.get("height"),
        "fps": render.get("fps"),
        "duration_s": render.get("duration_s"),
        "captions_burned": bool(render.get("captions", True)),
    }

    upload = outputs.get("upload") or {}
    youtube: dict[str, Any] = {
        "status": upload.get("status", "n/a"),
        "url": upload.get("video_url"),
        "video_id": upload.get("video_id"),
        "visibility": upload.get("visibility"),
    }

    mode = "premium" if any(p in PAID_PROVIDERS for p in providers.values()) else "free"

    degradation_entries: list[dict[str, Any]] = []
    for r in completed:
        if r["agent"] == "quality":
            degradation_entries.extend((r.get("output") or {}).get("degradation") or [])

    return {
        "schema_version": 1,
        "run_id": run_id,
        "generated_at": datetime.now(UTC).isoformat(),
        "mode": mode,
        "providers": providers,
        "video": video_specs,
        "captions_url": render.get("captions_url"),
        "thumbnail_url": (outputs.get("thumbnail") or {}).get("image_url"),
        "youtube": youtube,
        "cost": {
            "estimated_usd": estimated_cost,
            "currency": "USD",
        },
        "degradation": degradation_entries,
    }


def write_manifest(run_id: str, results: list[dict[str, Any]]) -> Path | None:
    """Persist the manifest next to the run's artifacts; None on failure."""
    try:
        root = Path(get_settings().media_dir) / "runs" / run_id
        root.mkdir(parents=True, exist_ok=True)
        path = root / MANIFEST_FILENAME
        path.write_text(
            json.dumps(build_manifest(run_id, results), indent=2),
            encoding="utf-8",
        )
        return path
    except Exception:  # noqa: BLE001 - never fail the run over bookkeeping
        return None


def manifest_path(run_id: str) -> Path:
    return Path(get_settings().media_dir) / "runs" / run_id / MANIFEST_FILENAME


def manifest_url(run_id: str) -> str | None:
    """/media URL of the manifest if it exists, else None."""
    if manifest_path(run_id).exists():
        return f"/media/runs/{run_id}/manifest.json"
    return None
