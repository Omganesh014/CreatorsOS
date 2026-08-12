"""Trend agent: identifies trending angles for the project niche.

Real mode grounds on YouTube data: niche search results plus regional
most-popular videos (best-effort, requires ``YOUTUBE_API_KEY``).
"""

from typing import Any

from app.pipeline.base import Agent
from app.pipeline.tools import youtube_search, youtube_trending


def _format(videos: list[dict[str, Any]]) -> str:
    return "\n".join(
        f"- {v['title']} (channel: {v.get('channel', '?')}, views: {v.get('view_count', '?')})"
        for v in videos
    )


class TrendAgent(Agent):
    name = "trend"
    description = "Identifies trending angles and a scoring viewpoint for the niche."
    input_keys = ()

    def gather_tools(self, config: dict[str, Any], context: dict[str, Any]) -> str:
        niche = config.get("niche", "")
        trending = _format(youtube_trending())
        niche_hits = _format(youtube_search(f"{niche} 2026"))
        parts = []
        if trending:
            parts.append(f"[YouTube] Most popular videos right now (US):\n{trending}")
        if niche_hits:
            parts.append(f"[YouTube] Top search results for {niche!r}:\n{niche_hits}")
        return "\n\n".join(parts)

    def mock(self, config: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        niche = config["niche"]
        audience = config["audience"]
        angle = f"the hidden playbook for {niche} that {audience} are sleeping on"
        return {
            "trends": [
                {
                    "title": f"{niche} in 2026: what actually works",
                    "reason": "Rapidly growing search volume for practical, no-fluff breakdowns",
                },
                {
                    "title": f"{niche}: mistakes that cost {audience} weeks",
                    "reason": "Anti-pattern content reliably over-indexes in this niche",
                },
                {
                    "title": f"one idea: the future of {niche}",
                    "reason": "Framing around a single provable claim boosts CTR",
                },
            ],
            "angle": angle,
            "score": 84,
        }
