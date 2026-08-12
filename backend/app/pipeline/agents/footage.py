"""Footage agent: gathers per-scene visual sources, cut to scene length.

Real mode searches Pexels (``PEXELS_API_KEY``) with the scene's visuals;
mock mode generates one gradient still per scene. Output clips are URLs the
render stage feeds into the final assembly.
"""

import logging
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
    input_keys = ("video",)
    render_stage = True

    def mock(self, config: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        settings = get_settings()
        scenes = context["video"]["scenes"]
        out_dir = artifact_dir(self.run_id, self.name)
        clips: list[dict[str, Any]] = []
        total = 0.0
        for i, scene in enumerate(scenes):
            path = out_dir / f"scene_{i:02d}.png"
            generate_scene_still(scene, path, settings.render_width, settings.render_height)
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
        scenes = context["video"]["scenes"]
        if not settings.pexels_api_key:
            logger.info("footage: no PEXELS_API_KEY; falling back to generated stills")
            return self.mock(config, context)

        import httpx

        out_dir = artifact_dir(self.run_id, self.name)
        clips: list[dict[str, Any]] = []
        total = 0.0
        with httpx.Client(timeout=60, follow_redirects=True) as client:
            for i, scene in enumerate(scenes):
                query = (scene.get("visuals") or [""])[0] or scene["description"]
                resp = client.get(
                    "https://api.pexels.com/videos/search",
                    params={"query": query, "per_page": 1, "orientation": "landscape"},
                    headers={"Authorization": settings.pexels_api_key},
                )
                if resp.status_code != 200:
                    raise RenderError(f"pexels error {resp.status_code}: {resp.text[:200]}")
                videos = resp.json().get("videos", [])
                stream_url = None
                if videos:
                    files = sorted(
                        videos[0].get("video_files", []),
                        key=lambda f: abs(f.get("width") or 0 - settings.render_width),
                    )
                    if files:
                        stream_url = files[0].get("link")
                if stream_url is None:
                    logger.warning("footage: no Pexels hit for %r; generating a still", query)
                    path = out_dir / f"scene_{i:02d}.png"
                    generate_scene_still(
                        scene, path, settings.render_width, settings.render_height
                    )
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
                            f"scale={settings.render_width}:{settings.render_height}:force_original_aspect_ratio=decrease,pad={settings.render_width}:{settings.render_height}:(ow-iw)/2:(oh-ih)/2",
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
