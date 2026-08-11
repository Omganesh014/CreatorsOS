"""SEO agent: metadata for search and discovery."""

from typing import Any

from app.pipeline.base import Agent


class SeoAgent(Agent):
    name = "seo"
    description = "Produces title, description, tags, keywords, and category."
    input_keys = ("script",)

    def mock(self, config: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        script = context["script"]
        seo_keywords = [config["niche"], f"{config['niche']} tips", "2026 guide", "creator tips"]
        return {
            "title": script["title"],
            "description": (
                f"{script['hook']} In this video we break down the research on "
                f"{config['niche']} with sources, then walk through the first step to start."
            ),
            "tags": [config["niche"], "tutorial", "guide", "2026", "how to"],
            "keywords": seo_keywords,
            "category": {
                "educational": "Education",
                "storytelling": "Entertainment",
                "listicle": "Howto & Style",
                "vlog": "Entertainment",
                "documentary": "Education",
                "tutorial": "Howto & Style",
                "opinion": "Entertainment",
            }[config["style"]],
        }
