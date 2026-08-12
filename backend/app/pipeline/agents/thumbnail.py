"""Thumbnail agent: picks the best frame from the rendered video and
composites the title into it.

Pipeline: sample frames at 1s/3s/5s/10s/15s from the final MP4 -> score
each with cheap heuristics (brightness, contrast, burned-caption strip
penalty, negative-space map) -> composite the SEO title into the emptiest
quadrant with Pillow -> ``thumbnail.png`` + ``image_url``.

When the render video is missing (or ffmpeg is unavailable) the agent
falls back to a gradient still with the title text, so every completed
run still ships a thumbnail. ``render_stage = True``: like the other
render-stage agents it writes per-run artifacts and is never cached.
"""

import logging
import shutil
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from app.config import get_settings
from app.pipeline.base import Agent
from app.pipeline.rendering import (
    artifact_dir,
    probe_duration,
    sample_frames,
)

logger = logging.getLogger(__name__)

# Sampling timestamps (plan: 1/3/5/10/15s), clamped to the video length.
SAMPLE_TIMES = [1.0, 3.0, 5.0, 10.0, 15.0]

# Relative height of the caption strip that earns a penalty when it is
# visually "burned in" (low texture, near-white).
CAPTION_STRIP_RATIO = 0.18

# Quadrant labels in reading order (top-left/right, bottom-left/right).
QUADRANTS = ("tl", "tr", "bl", "br")


def _grayscale(img: Image.Image) -> Image.Image:
    return img.convert("L")


def _mean_std(gray: Image.Image) -> tuple[float, float]:
    """(mean, std) of an 8-bit grayscale image via histogram arithmetic."""
    hist = gray.histogram()
    total = sum(hist)
    if total == 0:
        return 0.0, 0.0
    mean = sum(i * count for i, count in enumerate(hist)) / total
    variance = sum(((i - mean) ** 2) * count for i, count in enumerate(hist)) / total
    return mean, variance**0.5


def frame_score_img(img: Image.Image) -> dict[str, float]:
    """Score one frame: prefer readable brightness + contrast, penalize a
    uniform bright strip at the bottom (burned-in captions).

    Returns the raw metrics; ``frame_score`` combines them.
    """
    gray = _grayscale(img)
    width, height = gray.size
    mean, std = _mean_std(gray)

    strip_top = int(height * (1 - CAPTION_STRIP_RATIO))
    strip = gray.crop((0, strip_top, width, height))
    strip_mean, strip_std = _mean_std(strip)
    # A bright, near-uniform band is almost certainly burned captions.
    caption_strip_penalty = 1.0 if (strip_mean > 170 and strip_std < 22) else 0.0

    return {
        "brightness": mean,
        "contrast": std,
        "caption_strip_penalty": caption_strip_penalty,
    }


def frame_score(metrics: dict[str, float]) -> float:
    """Combine frame metrics into a 0..1 score.

    Prefers mid-brightness (readable overlays) and moderate-to-high
    contrast; subtracts the caption-strip penalty.
    """
    brightness = metrics["brightness"]
    contrast = metrics["contrast"]
    # Gaussian-ish falloff centred on ~140 luminance, 60 wide.
    brightness_term = 2.718281828 ** (-(((brightness - 140) / 60) ** 2))
    # Contrast maps to 0..1 over the 0..100 range (60+ is excellent).
    contrast_term = min(1.0, contrast / 60)
    penalty = metrics["caption_strip_penalty"]
    return round(max(0.0, 0.55 * brightness_term + 0.45 * contrast_term - 0.35 * penalty), 4)


def emptiest_quadrant(img: Image.Image, avoid_bottom: bool = True) -> str:
    """Which quadrant has the least visual clutter (negative-space map).

    The downscaled grayscale's per-quadrant std approximates local detail;
    the flattest quadrant wins. ``avoid_bottom`` discourages text over the
    burned-caption strip.
    """
    small = _grayscale(img).resize((32, 18), Image.BILINEAR)
    w, h = small.size
    mid_x, mid_y = w // 2, h // 2
    quads: dict[str, float] = {}
    for label, box in zip(
        QUADRANTS,
        [
            (0, 0, mid_x, mid_y),
            (mid_x, 0, w, mid_y),
            (0, mid_y, mid_x, h),
            (mid_x, mid_y, w, h),
        ],
        strict=True,
    ):
        _, std = _mean_std(small.crop(box))
        if avoid_bottom and label.startswith("b"):
            std += 8  # small nudge against the caption strip
        quads[label] = std
    return min(quads, key=quads.get)


def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    try:
        return ImageFont.truetype("DejaVuSans-Bold.ttf", size)
    except Exception:  # noqa: BLE001 - fall back to the bitmap default
        try:
            return ImageFont.load_default(size=size)
        except TypeError:
            return ImageFont.load_default()


def _wrap(text: str, font: ImageFont.ImageFont, max_px: int) -> list[str]:
    """Greedy word wrap to fit ``max_px`` pixels at ``font`` width."""
    words = text.split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if _font_width(font, candidate) <= max_px or not current:
            current = candidate
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines[:2]  # keep the title punchy


def _font_width(font: ImageFont.ImageFont, text: str) -> int:
    box = font.getbbox(text)
    return box[2] - box[0]


def composite_title(
    img: Image.Image,
    title: str,
    quadrant: str,
    colors: list[str] = ("#ffffff", "#f59e0b"),
) -> Image.Image:
    """Draw the title into a quadrant with an outline for readability."""
    work = img.convert("RGB")
    draw = ImageDraw.Draw(work)
    width, height = work.size
    size = max(28, round(min(width, height) * 0.075))
    font = _font(size)
    max_text_px = int(width * 0.72)
    lines = _wrap(title.upper(), font, max_text_px)[:2]

    line_h = size + 12
    block_h = line_h * len(lines)
    block_w = max((_font_width(font, ln) for ln in lines), default=0)

    # Emptiest quadrant keeps text ~clear of the caption strip.
    if quadrant == "tl":
        x, y = int(width * 0.06), int(height * 0.08)
    elif quadrant == "tr":
        x, y = int(width * 0.94 - block_w), int(height * 0.08)
    elif quadrant == "bl":
        x, y = int(width * 0.06), int(height * 0.92 - block_h)
    else:
        x, y = int(width * 0.94 - block_w), int(height * 0.92 - block_h)
    y = max(16, y)

    fill = colors[0] if colors else "#ffffff"
    accent = colors[1] if len(colors) > 1 else "#f59e0b"
    for i, line in enumerate(lines):
        ly = y + i * line_h
        # soft shadow then outline, so the text pops on any frame
        draw.text((x + 3, ly + 3), line, font=font, fill=(0, 0, 0))
        draw.text((x - 1, ly - 1), line, font=font, fill=(0, 0, 0))
        draw.text((x + 1, ly - 1), line, font=font, fill=fill)
        draw.text((x - 1, ly + 1), line, font=font, fill=fill)
        draw.text((x, ly), line, font=font, fill=fill)
    # thin accent underline
    draw.rectangle(
        [x, y + block_h + 4, x + min(block_w, int(width * 0.5)), y + block_h + 8], fill=accent
    )
    return work


def _gradient_canvas(width: int, height: int) -> Image.Image:
    """Two-stop vertical gradient canvas for the fallback thumbnail."""
    top = (22, 37, 60)
    bottom = (120, 90, 60)
    img = Image.new("RGB", (width, height), top)
    draw = ImageDraw.Draw(img)
    for y in range(height):
        t = y / max(1, height - 1)
        color = tuple(int(top[c] * (1 - t) + bottom[c] * t) for c in range(3))
        draw.line([(0, y), (width, y)], fill=color)
    return img


class ThumbnailAgent(Agent):
    name = "thumbnail"
    description = "Picks the best video frame and composites the title into it."
    input_keys = ("script", "seo", "render")
    prompt_version = "1.1"
    render_stage = True

    def _concept(self, config: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        """Concept fields come from script/SEO; kept deterministic so the
        composite output only depends on the video frame + title text."""
        style_map = {
            "educational": "clean minimal with big type",
            "storytelling": "cinematic high contrast",
            "listicle": "numbered cards grid",
            "vlog": "bright candid cutout",
            "documentary": "moody photo essay",
            "tutorial": "before/after split",
            "opinion": "bold reaction close-up",
        }
        seo = context.get("seo") or {}
        script = context.get("script") or {}
        return {
            "title_text": (seo.get("title") or script.get("hook") or "3-6 words from hook")[:80],
            "style": style_map[config["style"]],
            "colors": ["#ffffff", "#f59e0b"],
            "composition": (
                f"Subject left, title text right, accent bar, {config['niche']} motif behind."
            ),
        }

    def _render_frame_thumbnail(
        self,
        video_url: str,
        out_dir: Path,
        title: str,
        colors: list[str],
        width: int,
        height: int,
    ) -> dict[str, Any] | None:
        """Sample -> score -> pick -> composite. Returns None on any failure."""
        settings = get_settings()
        root = Path(settings.media_dir)
        video_path = (root / video_url[len("/media/"):]).resolve()
        if not video_path.exists():
            logger.info("thumbnail: render video missing; using gradient fallback")
            return None
        duration = probe_duration(str(video_path))
        times = [t for t in SAMPLE_TIMES if 0.5 <= t <= max(0.5, duration - 0.5)]
        samples = sample_frames(video_path, out_dir, times)
        if not samples:
            logger.info("thumbnail: no frames sampled; using gradient fallback")
            return None

        scored = [
            (t, path, frame_score(frame_score_img(Image.open(path))))
            for t, path in samples
        ]
        _, best_path, best_score = max(scored, key=lambda s: s[2])
        with Image.open(best_path) as frame:
            img = frame.copy()
            quadrant = emptiest_quadrant(img)
            composite = composite_title(img, title, quadrant, colors)
            composite = composite.resize((width, height), Image.LANCZOS)
            out = out_dir / "thumbnail.png"
            composite.save(out)

        return {
            "image_url": f"/media/runs/{self.run_id}/thumbnail/thumbnail.png",
            "source": "video-frame",
            "frame_time_s": next(t for t, p, _ in scored if p == best_path),
            "quadrant": quadrant,
            "brightness_score": float(best_score),
            "contrast_score": float(best_score),
        }

    def run(self, config: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        """Compose the thumbnail from the rendered video (or a gradient)."""
        settings = get_settings()
        out_dir = artifact_dir(self.run_id, self.name)
        concept = self._concept(config, context)

        render = context.get("render") or {}
        video_url = render.get("video_url") if isinstance(render, dict) else None

        if shutil.which("ffmpeg") is None or not video_url:
            self.report_progress(100)
            return {
                **concept,
                "image_url": None,
                "source": "concept",
                "frame_time_s": None,
                "quadrant": None,
                "width": settings.render_width,
                "height": settings.render_height,
            }

        picked = self._render_frame_thumbnail(
            video_url, out_dir, concept["title_text"], concept["colors"],
            settings.render_width, settings.render_height,
        )
        self.report_progress(100)
        if picked is None:
            # gradient fallback: still ship a thumbnail artifact
            work = _gradient_canvas(settings.render_width, settings.render_height)
            work = composite_title(work, concept["title_text"], "tl", concept["colors"])
            work.save(out_dir / "thumbnail.png", "PNG")
            picked = {
                "image_url": f"/media/runs/{self.run_id}/thumbnail/thumbnail.png",
                "source": "gradient",
                "frame_time_s": None,
                "quadrant": "tl",
            }
        return {
            **concept,
            "image_url": picked["image_url"],
            "source": picked["source"],
            "frame_time_s": picked["frame_time_s"],
            "quadrant": picked["quadrant"],
            "width": settings.render_width,
            "height": settings.render_height,
        }

    def mock(self, config: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        return self.run(config, context)

    def real(self, config: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        return self.run(config, context)
