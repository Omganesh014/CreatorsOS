"""Video agent: scene breakdown and total duration."""

from typing import Any

from app.pipeline.base import Agent


class VideoAgent(Agent):
    name = "video"
    description = "Plans scenes with visuals and durations."
    input_keys = ("script", "voice")

    def mock(self, config: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        script = context["script"]
        total = config["length_minutes"] * 60
        scene_count = max(3, min(8, len(script["sections"])))
        per_scene = total // scene_count
        remaining = total - per_scene * scene_count
        scenes = []
        for i in range(scene_count):
            heading = script["sections"][i % len(script["sections"])]["heading"]
            scenes.append(
                {
                    "description": f"Visual narration of '{heading}' with motion text overlays",
                    "duration_s": per_scene + (1 if i == scene_count - 1 else 0) * remaining,
                    "visuals": ["b-roll of workspaces", "screen capture mockups", "text callouts"],
                }
            )
        return {
            "scenes": scenes,
            "total_duration_s": total,
        }
