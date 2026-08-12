"""Upload agent: final metadata + scheduling; V1 returns a draft (no real upload)."""

from typing import Any

from app.pipeline.base import Agent


class UploadAgent(Agent):
    name = "upload"
    description = "Prepares upload metadata and schedule. Real upload is V3."
    input_keys = ("script", "seo", "video", "quality")

    def mock(self, config: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        script = context["script"]
        seo = context["seo"]
        return {
            "title": script["title"],
            "description": seo["description"],
            "scheduled_time": config["upload_time"],
            "visibility": "private",
            "video_url": None,
        }
