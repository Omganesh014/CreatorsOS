"""Thumbnail intelligence: scoring heuristics and the frame-pick composite."""

import shutil
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from app.config import get_settings
from app.pipeline.agents.thumbnail import (
    ThumbnailAgent,
    _gradient_canvas,
    composite_title,
    emptiest_quadrant,
    frame_score,
    frame_score_img,
)
from app.pipeline.base import validate_output
from app.pipeline.rendering import run_ffmpeg

RUN_ID = "thumb-test-run"
CONFIG = {
    "niche": "cooking",
    "length_minutes": 1,
    "style": "listicle",
    "audience": "home cooks",
    "language": "English",
    "upload_time": "18:00",
}
CONTEXT = {
    "script": {"hook": "Fast weeknight dinners"},
    "seo": {"title": "7 Fast Weeknight Dinners"},
}


def _agent(run_id: str = RUN_ID, progress=None) -> ThumbnailAgent:
    agent = ThumbnailAgent()
    agent.run_id = run_id
    agent.media_dir = get_settings().media_dir
    agent.on_progress = progress
    return agent


# ------------------------------------------------------------------ scoring


def test_frame_score_penalizes_burned_caption_strip() -> None:
    """A bright near-uniform bottom strip (burned captions) costs a penalty."""
    img = Image.new("RGB", (320, 180), (120, 90, 60))
    strip_top = int(180 * (1 - 0.18))
    ImageDraw.Draw(img).rectangle(
        [(0, strip_top), (320, 180)], fill=(245, 245, 245)
    )
    metrics = frame_score_img(img)
    assert metrics["caption_strip_penalty"] == 1.0
    clean_metrics = frame_score_img(Image.new("RGB", (320, 180), (120, 90, 60)))
    assert metrics["brightness"] > clean_metrics["brightness"]
    assert metrics["contrast"] < 60

    clean = Image.new("RGB", (320, 180), (120, 90, 60))
    clean_metrics = frame_score_img(clean)
    assert clean_metrics["caption_strip_penalty"] == 0.0
    # the penalty flag itself must drag the score down, all else equal
    assert frame_score({**metrics, "caption_strip_penalty": 0.0}) > frame_score(metrics)


def test_frame_score_weights_brightness_and_contrast() -> None:
    mid = frame_score({"brightness": 140, "contrast": 60, "caption_strip_penalty": 0.0})
    dark = frame_score({"brightness": 10, "contrast": 60, "caption_strip_penalty": 0.0})
    low_contrast = frame_score({"brightness": 140, "contrast": 5, "caption_strip_penalty": 0.0})
    punished = frame_score({"brightness": 140, "contrast": 60, "caption_strip_penalty": 1.0})
    assert mid == pytest.approx(1.0, abs=1e-3)
    assert mid > dark > 0
    assert mid > low_contrast > 0
    assert punished < mid


def test_emptiest_quadrant_flattest_region_wins() -> None:
    img = Image.new("RGB", (320, 180), (100, 100, 100))
    draw = ImageDraw.Draw(img)
    # clutter the top-left quadrant with a checkerboard
    for x in range(0, 80, 8):
        for y in range(0, 45, 8):
            if (x // 8 + y // 8) % 2:
                draw.rectangle([(x, y), (x + 8, y + 8)], fill=(0, 0, 0))
    assert emptiest_quadrant(img, avoid_bottom=True) != "tl"


def test_composite_title_draws_into_quadrant() -> None:
    img = Image.new("RGB", (320, 180), (40, 40, 40))
    out = composite_title(img, "Test Title", "tr", ["#ffffff", "#f59e0b"])
    assert out.size == img.size
    hist = out.convert("L").histogram()
    # white text pixels + accent bar appeared on a near-black canvas
    assert sum(hist[240:]) > 50


def test_gradient_canvas_dimensions() -> None:
    assert _gradient_canvas(320, 180).size == (320, 180)


# ------------------------------------------------------------------ frame pick

REAL_RUN = "thumb-real-run"
GRAD_RUN = "thumb-grad-run"


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg required")
def test_thumbnail_picks_frame_and_composites(tmp_path: Path) -> None:
    """Real render MP4 -> sampled/score/picked frame -> composited thumbnail."""
    video = tmp_path / "clip.mp4"
    run_ffmpeg(
        [
            "-f", "lavfi", "-i", "color=c=0x2a4a6a:s=320x180:d=4:r=24",
            "-c:v", "libx264", "-preset", "veryfast", str(video),
        ]
    )
    prefix = f"{get_settings().media_dir}/"
    render = {
        "video_url": f"/media/runs/{REAL_RUN}/render/video.mp4",
        "duration_s": 4.0,
        "width": 320,
        "height": 180,
        "captions": True,
        "fps": 24,
        "captions_url": f"/media/runs/{REAL_RUN}/render/captions.srt",
    }
    (Path(get_settings().media_dir) / "runs" / REAL_RUN / "render").mkdir(
        parents=True, exist_ok=True
    )
    video.replace(Path(str(render["video_url"]).replace("/media/", prefix, 1)))

    out = validate_output(
        "thumbnail", _agent(REAL_RUN).run(CONFIG, {"render": render, **CONTEXT})
    )

    assert out["source"] == "video-frame"
    assert out["image_url"] == f"/media/runs/{REAL_RUN}/thumbnail/thumbnail.png"
    assert out["frame_time_s"] in (1.0, 3.0)
    assert out["quadrant"] in ("tl", "tr", "bl", "br")
    thumb = Path(out["image_url"].replace("/media/", prefix, 1))
    assert thumb.exists()
    assert Image.open(thumb).size == (320, 180)


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg required")
def test_thumbnail_gradient_fallback_when_render_missing(tmp_path: Path) -> None:
    """No render video (or no ffmpeg): gradient still ships a thumbnail."""
    prefix = f"{get_settings().media_dir}/"
    render = {"video_url": f"/media/runs/{GRAD_RUN}/render/video.mp4", "duration_s": 4.0}
    out = validate_output(
        "thumbnail", _agent(GRAD_RUN).run(CONFIG, {"render": render, **CONTEXT})
    )
    assert out["source"] == "gradient"
    thumb = Path(out["image_url"].replace("/media/", prefix, 1))
    assert thumb.exists()
    assert Image.open(thumb).size == (320, 180)


def test_thumbnail_concept_only_when_no_video_and_no_ffmpeg(monkeypatch) -> None:
    """Without a video_url the agent returns the concept, no artifact."""
    import shutil as _shutil

    monkeypatch.setattr(_shutil, "which", lambda _name: None)
    out = _agent().run(CONFIG, {"render": {}, **CONTEXT})
    assert out["source"] == "concept"
    assert out["image_url"] is None
    assert out["frame_time_s"] is None
    assert out["width"] == 320 and out["height"] == 180
