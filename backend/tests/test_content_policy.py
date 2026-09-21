"""Content-policy gate: a rejected quality review blocks the upload agent."""

import time

from conftest import make_project

from app.pipeline.agents.quality import QualityAgent

DISAPPROVING = {
    "dimensions": [
        {"name": "Accuracy", "score": 45},
        {"name": "Research quality", "score": 30},
        {"name": "Hook", "score": 20},
        {"name": "Retention potential", "score": 15},
        {"name": "Originality", "score": 40},
        {"name": "SEO", "score": 25},
        {"name": "Policy safety", "score": 60},
        {"name": "Citation quality", "score": 10},
        {"name": "Thumbnail appeal", "score": 50},
    ],
    "score": 3,
    "decision": "regenerate",
    "issues": ["unsafe claim"],
    "fixes": ["remove the claim"],
    "approved": False,
}


def _wait_for_terminal(
    client, run_id: str, timeout: float = 10.0, headers: dict | None = None
) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        detail = client.get(f"/runs/{run_id}", headers=headers or {}).json()
        if detail.get("status") in ("completed", "failed", "cancelled"):
            return detail
        time.sleep(0.05)
    raise AssertionError(f"run {run_id} did not reach a terminal state in time")


def test_content_policy_blocks_upload(client, auth_headers, monkeypatch):
    monkeypatch.setattr(
        QualityAgent, "mock", lambda self, config, context: dict(DISAPPROVING)
    )

    project = make_project(client, auth_headers)
    run = client.post(f"/projects/{project['id']}/runs", headers=auth_headers).json()
    detail = _wait_for_terminal(client, run["id"], headers=auth_headers)

    assert detail["status"] == "failed"
    assert "quality" in detail["error"]
    results = {r["agent"]: r for r in detail["results"]}
    assert results["quality"]["status"] == "completed"
    assert results["upload"]["status"] == "failed"
    assert "quality approval" in results["upload"]["error"]
    assert all(
        r["status"] == "completed"
        for r in detail["results"]
        if r["agent"] != "upload"
    )


# ---------------------------------------------------------------- honesty


def _quality_output(voice_score: int, visual_score: int, **kwargs) -> dict:
    return {
        "dimensions": [
            {"name": "Accuracy", "score": 90},
            {"name": "Research quality", "score": 88},
            {"name": "Hook", "score": 90},
            {"name": "Retention potential", "score": 85},
            {"name": "Originality", "score": 80},
            {"name": "SEO", "score": 90},
            {"name": "Policy safety", "score": 100},
            {"name": "Citation quality", "score": 88},
            {"name": "Voice quality", "score": voice_score},
            {"name": "Visual quality", "score": visual_score},
            {"name": "Thumbnail appeal", "score": 85},
        ],
        "score": 88,
        "decision": "approve",
        "issues": [],
        "fixes": [],
        "approved": True,
        "degradation": [],
        **kwargs,
    }


def test_real_mode_honesty_caps_synthetic_voice_and_forces_revise() -> None:
    agent = QualityAgent()
    context = {"tts": {"source": "synthetic"}, "footage": {"clips": [{"source": "pexels"}]}}
    out = agent._apply_honesty(_quality_output(90, 90), context)

    voice = next(d for d in out["dimensions"] if d["name"] == "Voice quality")
    assert voice["score"] == 40  # DEGRADED_CAP
    assert "capped by honesty rule" in voice["note"]
    visual = next(d for d in out["dimensions"] if d["name"] == "Visual quality")
    assert visual["score"] == 90  # untouched
    assert len(out["degradation"]) == 1
    assert out["degradation"][0]["component"] == "Voice"
    assert out["degradation"][0]["provider"] == "synthetic-beeps"
    assert any("TTS chain degraded" in d["reason"] for d in out["degradation"])
    assert out["decision"] == "revise"
    assert out["approved"] is False


def test_real_mode_honesty_caps_generated_footage() -> None:
    agent = QualityAgent()
    context = {"tts": {"source": "edge-tts"}, "footage": {"clips": [{"source": "generated"}]}}
    out = agent._apply_honesty(_quality_output(90, 90), context)

    visual = next(d for d in out["dimensions"] if d["name"] == "Visual quality")
    assert visual["score"] == 40
    assert out["degradation"][0]["component"] == "Visual"
    assert out["decision"] == "revise"
    assert out["degradation"][0]["provider"] == "generated-stills"


def test_real_mode_no_degradation_keeps_output() -> None:
    agent = QualityAgent()
    context = {"tts": {"source": "elevenlabs"}, "footage": {"clips": [{"source": "pexels"}]}}
    out = agent._apply_honesty(_quality_output(90, 90), context)
    assert out["decision"] == "approve"
    assert out["degradation"] == []
    assert all(
        d["score"] == 90
        for d in out["dimensions"]
        if d["name"] in ("Voice quality", "Visual quality")
    )
