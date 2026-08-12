"""Competitor agent: analyzes competing videos in the niche.

Real mode searches YouTube for the niche (requires ``YOUTUBE_API_KEY``).
"""

from typing import Any

from app.pipeline.base import Agent
from app.pipeline.tools import youtube_search


class CompetitorAgent(Agent):
    name = "competitor"
    description = "Analyzes competing videos and names a differentiator."
    input_keys = ("trend", "research")

    def gather_tools(self, config: dict[str, Any], context: dict[str, Any]) -> str:
        niche = config.get("niche", "")
        hits = youtube_search(niche)
        if not hits:
            return ""
        lines = [f"- {h['title']} (channel: {h.get('channel', '?')})" for h in hits]
        return f"[YouTube] Competing videos for {niche!r}:\n" + "\n".join(lines)

    def mock(self, config: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        niche = config["niche"]
        return {
            "videos": [
                {
                    "title": f"Everything about {niche} in 30 minutes",
                    "channel": "ExampleTech (mock)",
                    "strengths": ["Deep coverage", "Strong thumbnail"],
                    "weaknesses": ["Runs long", "No actionable steps"],
                },
                {
                    "title": f"I tried {niche} for 30 days",
                    "channel": "ExampleVlogs (mock)",
                    "strengths": ["Personal story", "High watch time"],
                    "weaknesses": ["Light on facts", "Clicks through poor"],
                },
            ],
            "differentiator": (
                "A shorter, fact-first video that pairs the research evidence "
                "with a single clear action for the viewer."
            ),
        }
