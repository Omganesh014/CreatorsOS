"""Thumbnail agent: thumbnail concept from script + SEO metadata."""

from typing import Any

from app.pipeline.base import Agent


class ThumbnailAgent(Agent):
    name = "thumbnail"
    description = "Designs the thumbnail concept: text, style, colors, composition."
    input_keys = ("script", "seo")

    def mock(self, config: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        style_map = {
            "educational": "clean minimal with big type",
            "storytelling": "cinematic high contrast",
            "listicle": "numbered cards grid",
            "vlog": "bright candid cutout",
            "documentary": "moody photo essay",
            "tutorial": "before/after split",
            "opinion": "bold reaction close-up",
        }
        return {
            "title_text": "3-6 words from hook",
            "style": style_map[config["style"]],
            "colors": ["#0ea5e9", "#f97316", "#ffffff"],
            "composition": (
                f"Subject left, title text right, accent bar, {config['niche']} motif behind."
            ),
        }
