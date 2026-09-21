"""Footage agent: gathers per-scene visual sources, cut to scene length.

Real mode searches Pexels (``PEXELS_API_KEY``) with the scene's visuals;
mock mode generates one gradient still per scene. Output clips are URLs the
render stage feeds into the final assembly.
"""

import logging
from pathlib import Path
from typing import Any

from app.config import get_settings
from app.pipeline.base import Agent
from app.pipeline.rendering import (
    RenderError,
    artifact_dir,
    generate_scene_still,
    run_ffmpeg,
)

logger = logging.getLogger(__name__)


class FootageAgent(Agent):
    name = "footage"
    description = "Collects and cuts stock footage (or generated stills) per scene."
    # ``tts`` is needed only for the talking-head avatar path (its narration
    # audio + timing); the stock/stills path uses only ``video``.
    input_keys = ("video", "tts")
    render_stage = True

    def _try_avatar(
        self, settings: Any, context: dict[str, Any], out_dir: Path
    ) -> dict[str, Any] | None:
        """Render one full-length talking-head clip lip-synced to the narration.

        Returns a single-clip dict on success, or ``None`` to signal the caller
        to fall back to the stock/stills path (no key, no audio, or a provider
        failure — all non-fatal by design)."""
        from app.pipeline.avatar import AvatarError, render_talking_head

        tts = context.get("tts") if isinstance(context.get("tts"), dict) else {}
        audio_url = tts.get("audio_url")
        duration = float(tts.get("duration_s") or 0.0)
        if not audio_url or duration <= 0:
            logger.warning("footage: avatar enabled but narration audio missing; falling back")
            return None

        audio_path = (Path(settings.media_dir) / audio_url[len("/media/"):]).resolve()
        text = " ".join(seg.get("text", "") for seg in (tts.get("segments") or []))
        out_path = out_dir / "avatar.mp4"
        try:
            provider = render_talking_head(
                settings, audio_path=audio_path, text=text, out_path=out_path
            )
        except AvatarError as exc:
            logger.warning("footage: avatar render failed (%s); falling back to stock/stills", exc)
            return None

        self.report_progress(100)
        return {
            "index": 0,
            "url": f"/media/runs/{self.run_id}/footage/avatar.mp4",
            "source": "avatar",
            "duration_s": round(duration, 2),
            "description": f"AI presenter ({provider}) narrating the full script",
        }

    def mock(self, config: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        settings = get_settings()
        width, height = settings.effective_render_dimensions
        scenes = context["video"]["scenes"]
        out_dir = artifact_dir(self.run_id, self.name)
        clips: list[dict[str, Any]] = []
        total = 0.0
        for i, scene in enumerate(scenes):
            path = out_dir / f"scene_{i:02d}.png"
            generate_scene_still(scene, path, width, height)
            clips.append(
                {
                    "index": i,
                    "url": f"/media/runs/{self.run_id}/footage/scene_{i:02d}.png",
                    "source": "generated",
                    "duration_s": scene["duration_s"],
                    "description": scene["description"],
                }
            )
            total += scene["duration_s"]
            self.report_progress(round((i + 1) / len(scenes) * 100))
        return {"clips": clips, "total_duration_s": round(total, 2)}

    def real(self, config: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        settings = get_settings()
        width, height = settings.effective_render_dimensions
        scenes = context["video"]["scenes"]
        out_dir = artifact_dir(self.run_id, self.name)

        # Talking-head avatar: one presenter clip lip-synced to the narration
        # replaces per-scene footage. Any failure falls through to stock/stills.
        if settings.avatar_enabled:
            avatar_clip = self._try_avatar(settings, context, out_dir)
            if avatar_clip is not None:
                return {"clips": [avatar_clip], "total_duration_s": avatar_clip["duration_s"]}
            logger.info("footage: avatar path unavailable; using stock/stills")

        if not settings.pexels_api_key:
            logger.info("footage: no PEXELS_API_KEY; falling back to generated stills")
            return self.mock(config, context)

        import httpx

        out_dir = artifact_dir(self.run_id, self.name)
        clips: list[dict[str, Any]] = []
        total = 0.0
        orientation = "portrait" if settings.is_portrait else "landscape"
        with httpx.Client(timeout=60, follow_redirects=True) as client:
            for i, scene in enumerate(scenes):
                query = (scene.get("visuals") or [""])[0] or scene["description"]
                resp = client.get(
                    "https://api.pexels.com/videos/search",
                    params={"query": query, "per_page": 1, "orientation": orientation},
                    headers={"Authorization": settings.pexels_api_key},
                )
                if resp.status_code != 200:
                    raise RenderError(f"pexels error {resp.status_code}: {resp.text[:200]}")
                videos = resp.json().get("videos", [])
                stream_url = None
                if videos:
                    files = sorted(
                        videos[0].get("video_files", []),
                        key=lambda f: abs((f.get("width") or 0) - width),
                    )
                    if files:
                        stream_url = files[0].get("link")
                if stream_url is None:
                    logger.warning("footage: no Pexels hit for %r; generating a still", query)
                    path = out_dir / f"scene_{i:02d}.png"
                    generate_scene_still(scene, path, width, height)
                    url = f"/media/runs/{self.run_id}/footage/scene_{i:02d}.png"
                    src = "generated"
                else:
                    raw = out_dir / f"scene_{i:02d}_raw.mp4"
                    raw.write_bytes(client.get(stream_url).content)
                    cut = out_dir / f"scene_{i:02d}.mp4"
                    run_ffmpeg(
                        [
                            "-i",
                            str(raw),
                            "-t",
                            str(int(scene["duration_s"])),
                            "-vf",
                            f"scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2",
                            "-c:v",
                            "libx264",
                            "-preset",
                            "veryfast",
                            "-pix_fmt",
                            "yuv420p",
                            str(cut),
                        ]
                    )
                    raw.unlink(missing_ok=True)
                    url = f"/media/runs/{self.run_id}/footage/scene_{i:02d}.mp4"
                    src = "pexels"
                clips.append(
                    {
                        "index": i,
                        "url": url,
                        "source": src,
                        "duration_s": scene["duration_s"],
                        "description": scene["description"],
                    }
                )
                total += scene["duration_s"]
                self.report_progress(round((i + 1) / len(scenes) * 100))
        return {"clips": clips, "total_duration_s": round(total, 2)}
