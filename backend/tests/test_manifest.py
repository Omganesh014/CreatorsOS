"""Manifest: honest bill of materials per completed run + its API surface."""

import json
import time

from conftest import make_project

from app.pipeline.manifest import build_manifest, manifest_path, manifest_url, write_manifest
from app.pipeline.registry import AGENT_ORDER


def _completed_results() -> list[dict]:
    """A full run's completed rows with the mix that triggers premium mode."""
    rows = []
    for name in AGENT_ORDER:
        rows.append(
        {"agent": name, "status": "completed", "model": None, "cost_usd": 0.0, "output": {}}
    )
    rows[0]["model"] = "gemini-2.5-flash"  # llm provider (trend)
    rows[0]["cost_usd"] = 0.0004
    rows[2]["model"] = "gemini-2.5-flash"  # research provider
    rows[2]["cost_usd"] = 0.0012
    rows[8]["output"] = {"source": "edge-tts", "audio_url": "/media/runs/x/tts/narration.mp3"}
    rows[9]["output"] = {"clips": [{"source": "generated"}]}
    rows[10]["output"] = {
        "width": 1280, "height": 720, "fps": 24, "duration_s": 120.5,
        "captions": True, "captions_url": "/media/runs/x/render/captions.srt",
    }
    rows[11]["output"] = {
        "image_url": "/media/runs/x/thumbnail/thumbnail.png", "source": "video-frame"
    }
    rows[12]["output"] = {"degradation": [
        {"component": "Visual", "provider": "generated-stills", "reason": "no pexels"}
    ]}
    return rows


def test_build_manifest_schema() -> None:
    manifest = build_manifest("run-123", _completed_results())

    assert manifest["schema_version"] == 1
    assert manifest["run_id"] == "run-123"
    assert set(manifest) == {
        "schema_version", "run_id", "generated_at", "mode", "providers",
        "video", "captions_url", "thumbnail_url", "youtube", "cost", "degradation",
    }
    # full provider map covers every pipeline stage
    assert set(manifest["providers"]) == {
        "llm", "research", "tts", "footage", "render", "thumbnail",
        "upload",
    }
    assert manifest["providers"]["tts"] == "edge-tts"
    assert manifest["providers"]["footage"] == "generated"
    assert manifest["providers"]["thumbnail"] == "video-frame"
    assert manifest["providers"]["render"] == "ffmpeg"
    assert manifest["providers"]["upload"] == "n/a"
    # cost summed from AgentResult rows
    assert manifest["cost"] == {"estimated_usd": 0.0016, "currency": "USD"}
    # video specs come from the render output, not hard-coded
    assert manifest["video"] == {
        "width": 1280, "height": 720, "fps": 24, "duration_s": 120.5,
        "captions_burned": True,
    }
    assert manifest["captions_url"] == "/media/runs/x/render/captions.srt"
    assert manifest["thumbnail_url"] == "/media/runs/x/thumbnail/thumbnail.png"
    assert manifest["youtube"] == {
        "status": "n/a", "url": None, "video_id": None, "visibility": None,
    }
    # degradation entries carried through from the quality agent
    assert manifest["degradation"] == [
        {"component": "Visual", "provider": "generated-stills", "reason": "no pexels"}
    ]
    # a paid provider (gemini llm) flips the mode to premium
    assert manifest["mode"] == "premium"


def test_build_manifest_free_mode_and_mock_providers() -> None:
    rows = [{"agent": n, "status": "completed", "model": None, "cost_usd": 0.0,
             "output": {}} for n in AGENT_ORDER]
    rows[8]["output"] = {"source": "synthetic"}  # tts degraded
    rows[9]["output"] = {"clips": [{"source": "generated"}]}
    manifest = build_manifest("run-free", rows)
    assert manifest["mode"] == "free"
    assert manifest["providers"] == {
        "llm": "mock", "research": "mock", "tts": "synthetic", "footage": "generated",
        "render": "ffmpeg", "thumbnail": "concept", "upload": "n/a",
    }
    assert manifest["cost"]["estimated_usd"] == 0.0
    assert manifest["video"]["width"] is None  # no render output yet


def test_manifest_persists_next_to_artifacts(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr("app.pipeline.manifest.get_settings", lambda: _settings(tmp_path))
    rows = [
        {"agent": n, "status": "completed", "model": None, "cost_usd": 0.0, "output": {}}
        for n in AGENT_ORDER
    ]
    path = write_manifest("run-persist", rows)
    assert path is not None and path.exists()
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["run_id"] == "run-persist"
    assert manifest_path("run-persist") == path
    assert manifest_url("run-persist") == "/media/runs/run-persist/manifest.json"
    assert manifest_url("run-missing") is None


def _settings(tmp_path):
    from app.config import Settings

    return Settings(media_dir=str(tmp_path))


def _wait_for_terminal(
    client, run_id: str, timeout: float = 15.0, headers: dict | None = None
) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        detail = client.get(f"/runs/{run_id}", headers=headers or {}).json()
        if detail.get("status") in ("completed", "failed", "cancelled"):
            return detail
        time.sleep(0.05)
    raise AssertionError(f"run {run_id} did not reach a terminal state in time")


def test_manifest_endpoint_and_run_detail(client, auth_headers) -> None:
    """Completed run: manifest served, RunDetail.manifest_url wired."""
    project = make_project(client, auth_headers)
    run = client.post(f"/projects/{project['id']}/runs", headers=auth_headers).json()
    _wait_for_terminal(client, run["id"], headers=auth_headers)

    detail = client.get(f"/runs/{run['id']}", headers=auth_headers).json()
    assert detail["status"] == "completed"
    assert detail["manifest_url"] == f"/media/runs/{run['id']}/manifest.json"
    # /media is protected: anonymous reads are rejected, authenticated ones pass.
    assert client.get(detail["manifest_url"]).status_code == 401
    media = client.get(detail["manifest_url"], headers=auth_headers)
    assert media.status_code == 200

    manifest = client.get(f"/runs/{run['id']}/manifest", headers=auth_headers).json()
    assert manifest["schema_version"] == 1
    assert manifest["run_id"] == run["id"]
    assert set(manifest["providers"]) == {
        "llm", "research", "tts", "footage", "render", "thumbnail",
        "upload",
    }
    # mock-mode run: honest free list, no paid providers
    assert manifest["mode"] == "free"
    assert manifest["providers"]["tts"] in ("edge-tts", "synthetic")
    assert manifest["providers"]["thumbnail"] in ("video-frame", "gradient", "concept")
    assert manifest["video"]["width"] is not None
    cost = manifest["cost"]["estimated_usd"]
    assert cost >= 0.0 and isinstance(cost, float)

    # before a run exists the endpoint 404s
    assert client.get("/runs/does-not-exist/manifest").status_code == 404
