"""Render-stage agents (tts / footage / render / thumbnail) and their artifacts."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from PIL import Image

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
    assert RENDER_STAGES == ("tts", "footage", "render", "thumbnail")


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
    assert out["captions_url"] == f"/media/runs/{RUN_ID}/render/captions.srt"
    mp4 = Path(out["video_url"].replace("/media/", f"{get_settings().media_dir}/", 1))
    assert mp4.exists() and mp4.stat().st_size > 10_000
    for suffix in ("captions.srt", "assembly.mp4", "concat.txt"):
        assert (mp4.parent / suffix).exists()
    _assert_mp4_streams(mp4, duration=out["duration_s"])


def _assert_mp4_streams(mp4: Path, duration: float) -> None:
    """ffprobe the final MP4: H.264 + AAC present, specs match the output."""
    proc = subprocess.run(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "stream=codec_type,codec_name,width,height,avg_frame_rate",
            "-of", "json", str(mp4),
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0, proc.stderr
    streams = json.loads(proc.stdout)["streams"]
    video = next(s for s in streams if s["codec_type"] == "video")
    assert video["codec_name"] == "h264"
    assert (video["width"], video["height"]) == (
        get_settings().render_width, get_settings().render_height,
    )
    num, den = map(int, video["avg_frame_rate"].split("/"))
    assert num / den == 24
    audio = next(s for s in streams if s["codec_type"] == "audio")
    assert audio["codec_name"] == "aac"
    assert get_settings().render_width == 320  # conftest shrinks output for speed


def test_full_api_run_renders_video(client, auth_headers) -> None:
    """Mock pipeline end-to-end through the API: 14 agents, verified claims,
    honest quality review, final MP4 + captions + thumbnail served."""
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
    detail = client.get(f"/runs/{run['id']}", headers=auth_headers).json()
    assert detail["status"] == "completed"

    by_agent = {r["agent"]: r for r in detail["results"]}
    assert all(
        name in by_agent
        for name in ("tts", "footage", "render", "thumbnail", "quality", "research")
    )

    # research: verified-claims ratio is healthy (>= 50% of claims verified)
    research = by_agent["research"]["output"]
    claims = research["claims"]
    assert claims
    verified_ratio = sum(1 for c in claims if c["verified"]) / len(claims)
    assert verified_ratio >= 0.5

    # quality: mock demo approves without degradation entries
    quality = by_agent["quality"]["output"]
    assert quality["decision"] == "approve"
    assert quality["approved"] is True
    assert quality["degradation"] == []
    assert {"Voice quality", "Visual quality"} <= {d["name"] for d in quality["dimensions"]}

    render_result = by_agent["render"]
    assert render_result["artifact_url"] == f"/media/runs/{run['id']}/render/video.mp4"
    assert render_result["output"]["captions"] is True

    media_prefix = "/media/"
    # /media is protected — authenticated fetch (and verify the anonymous
    # one is rejected, proving artifacts are no longer world-readable).
    assert client.get(render_result["artifact_url"]).status_code == 401
    video = client.get(render_result["artifact_url"], headers=auth_headers)
    assert video.status_code == 200
    assert len(video.content) > 10_000
    mp4 = Path(
        render_result["artifact_url"].replace(media_prefix, f"{get_settings().media_dir}/", 1)
    )
    _assert_mp4_streams(mp4, duration=render_result["output"]["duration_s"])

    # captions SRT artifact exists and is served
    srt_url = render_result["output"]["captions_url"]
    assert srt_url == f"/media/runs/{run['id']}/render/captions.srt"
    srt = client.get(srt_url, headers=auth_headers)
    assert srt.status_code == 200
    assert b"-->" in srt.content and len(srt.content) > 100
    assert (mp4.parent / "captions.srt").exists()

    # thumbnail: artifact exists with expected dimensions
    thumb = by_agent["thumbnail"]["output"]
    assert thumb["image_url"] == f"/media/runs/{run['id']}/thumbnail/thumbnail.png"
    thumb_resp = client.get(thumb["image_url"], headers=auth_headers)
    assert thumb_resp.status_code == 200
    with Image.open(
        Path(thumb["image_url"].replace(media_prefix, f"{get_settings().media_dir}/", 1))
    ) as img:
        assert img.size == (get_settings().render_width, get_settings().render_height)
    assert thumb["source"] in ("video-frame", "gradient")

    # manifest: written for the run, exposes the honest provider map
    assert detail["manifest_url"] == f"/media/runs/{run['id']}/manifest.json"
    manifest = client.get(f"/runs/{run['id']}/manifest", headers=auth_headers).json()
    # Mock mode still uses the keyless Edge TTS provider when it is reachable;
    # synthetic audio is its intended offline fallback.
    assert manifest["providers"]["tts"] in ("edge-tts", "synthetic")
    assert manifest["providers"]["footage"] == "generated"
    assert manifest["providers"]["render"] == "ffmpeg"
    assert manifest["mode"] == "free"
