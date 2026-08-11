"""Research agent: gathers verifiable facts supporting the trend angle.

Real mode runs a web search for the trend angle and cites sources
(provider-driven via ``WEB_SEARCH_PROVIDER``/``WEB_SEARCH_API_KEY``).
"""

from typing import Any

from app.pipeline.base import Agent
from app.pipeline.tools import web_search


class ResearchAgent(Agent):
    name = "research"
    description = "Gathers verifiable facts and a summary supporting the trend angle."
    input_keys = ("trend",)

    def gather_tools(self, config: dict[str, Any], context: dict[str, Any]) -> str:
        angle = context.get("trend", {}).get("angle", config.get("niche", ""))
        hits = web_search(angle)
        if not hits:
            return ""
        lines = [f"- {h['title']} — {h['url']}" for h in hits]
        return f"Search results for {angle!r}:\n" + "\n".join(lines)

    def mock(self, config: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        angle = context["trend"]["angle"]
        return {
            "facts": [
                {
                    "claim": (
                        f"Adoption of {config['niche']} tools grew "
                        "double-digit year over year."
                    ),
                    "source": "industry benchmark report (mock)",
                },
                {
                    "claim": (
                        "Audiences favor short, self-contained takeaways over "
                        "long walkthroughs."
                    ),
                    "source": "platform engagement study (mock)",
                },
                {
                    "claim": (
                        "Early adopters in this space report editing overhead "
                        "as the top bottleneck."
                    ),
                    "source": "practitioner survey (mock)",
                },
            ],
            "summary": (
                f"Supported evidence suggests the winning angle is {angle}, "
                f"backed by adoption growth and a clear pain point."
            ),
        }
