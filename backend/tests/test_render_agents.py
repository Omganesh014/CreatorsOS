"""Render-stage agents (tts / footage / render) and their artifacts."""

import shutil
from pathlib import Path

import pytest

from app.config import get_settings
from app.pipeline.agents.footage import FootageAgent
from app.pipeline.agents.render import RenderAgent
from app.pipeline.agents.tts import TtsAgent
from app.pipeline.base import validate_output
from app.pipeline.registry import RENDER_STAGES

pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None, reason="ffmpeg required for render tests"
)

RUN_ID = "render-test-run"
CONFIG = {
    "niche": "cooking",
    "length_minutes": 1,
    "style": "listicle",
    "audience": "home cooks",
    "language": "English",
    "upload_time": "18:00",
}
VOICE = {
    "lines": [
        {"text": "Hook line", "speaker": "narrator", "tone": "warm"},
        {"text": "Body paragraph", "speaker": "narrator", "tone": "warm"},
    ],
    "narrator_style": "clear",
}
VIDEO = {
    "scenes": [
        {"description": "Scene one", "duration_s": 12, "visuals": ["b-roll of kitchens"]},
        {"description": "Scene two", "duration_s": 8, "visuals": ["text callouts"]},
    ],
    "total_duration_s": 20,
}


def _agent(cls, progress=None):
    agent = cls()
    agent.run_id = RUN_ID
    agent.media_dir = get_settings().media_dir
    agent.on_progress = progress
    return agent


def test_render_stages_excluded_from_cache() -> None:
    assert RENDER_STAGES == ("tts", "footage", "render")


def test_tts_mock_synthesizes_wav_and_timings() -> None:
    steps: list[float] = []
    out = validate_output("tts", _agent(TtsAgent, steps.append).mock(CONFIG, {"voice": VOICE}))
    assert out["source"] == "synthetic"
    assert out["audio_url"] == f"/media/runs/{RUN_ID}/tts/narration.wav"
    wav = Path(out["audio_url"].replace("/media/", f"{get_settings().media_dir}/", 1))
    assert wav.exists() and wav.stat().st_size > 1000
    assert len(out["segments"]) == 2
    # caption timing is contiguous and capped by the audio length
    assert out["segments"][0]["start_s"] == 0.0
    assert out["segments"][1]["start_s"] >= out["segments"][0]["end_s"]
    assert out["segments"][-1]["end_s"] <= out["duration_s"] + 1e-6
    assert steps == [100.0]


def test_footage_mock_generates_stills() -> None:
    steps: list[float] = []
    out = validate_output(
        "footage", _agent(FootageAgent, steps.append).mock(CONFIG, {"video": VIDEO})
    )
    assert len(out["clips"]) == 2
    for clip in out["clips"]:
        assert clip["source"] == "generated"
        png = Path(clip["url"].replace("/media/", f"{get_settings().media_dir}/", 1))
        assert png.exists()
    assert steps == [50.0, 100.0]


def test_render_mock_assembles_mp4_with_captions() -> None:
    tts = _agent(TtsAgent).mock(CONFIG, {"voice": VOICE})
    footage = _agent(FootageAgent).mock(CONFIG, {"video": VIDEO})
    render = _agent(RenderAgent)
    out = validate_output(
        "render",
        render.mock(CONFIG, {"voice": VOICE, "video": VIDEO, "tts": tts, "footage": footage}),
    )
    assert out["video_url"] == f"/media/runs/{RUN_ID}/render/video.mp4"
    assert out["captions"] is True
    assert out["duration_s"] > 0
    mp4 = Path(out["video_url"].replace("/media/", f"{get_settings().media_dir}/", 1))
    assert mp4.exists() and mp4.stat().st_size > 10_000
    for suffix in ("captions.srt", "assembly.mp4", "concat.txt"):
        assert (mp4.parent / suffix).exists()


def test_full_api_run_renders_video(client, auth_headers) -> None:
    """Mock pipeline end-to-end through the API: 14 agents, final MP4 served."""
    project = client.post(
        "/projects",
        json={
            "name": "Render e2e",
            "niche": "cooking",
            "length_minutes": 1,
            "style": "listicle",
            "audience": "home cooks",
            "language": "English",
            "upload_time": "18:00",
        },
        headers=auth_headers,
    ).json()
    run = client.post(f"/projects/{project['id']}/runs", headers=auth_headers).json()
    detail = client.get(f"/runs/{run['id']}").json()
    assert detail["status"] == "completed"

    agents = [r["agent"] for r in detail["results"]]
    for stage in ("tts", "footage", "render"):
        assert stage in agents

    render_result = next(r for r in detail["results"] if r["agent"] == "render")
    assert render_result["artifact_url"] == f"/media/runs/{run['id']}/render/video.mp4"
    assert render_result["output"]["captions"] is True

    video = client.get(render_result["artifact_url"])
    assert video.status_code == 200
    assert len(video.content) > 10_000