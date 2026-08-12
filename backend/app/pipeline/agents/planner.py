"""Research Planner agent: decides *what* to search for before searching.

Sits between trend and research. Given the trend angle it produces a focused
research brief: a ranked list of concrete queries (web + YouTube) with the
rationale per query, so the research stage executes a plan instead of
guessing searches from an LLM-generated blob. Mock mode returns a
deterministic plan derived from the niche.
"""

from typing import Any

from app.pipeline.base import Agent


class PlannerAgent(Agent):
    name = "planner"
    description = "Plans the research: ranked web/YouTube queries and a focus brief."
    input_keys = ("trend",)
    model_tier = "default"

    def mock(self, config: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        niche = config["niche"]
        angle = context["trend"]["angle"]
        queries = [
            {
                "query": f"{niche} latest developments 2026",
                "rationale": "Fresh developments to anchor the trend angle",
                "source": "web",
                "priority": 5,
            },
            {
                "query": f"{niche} statistics growth data",
                "rationale": "Quantifiable evidence (adoption/growth numbers)",
                "source": "web",
                "priority": 5,
            },
            {
                "query": f"{niche} common mistakes misconceptions",
                "rationale": "Anti-pattern content the angle can call out",
                "source": "web",
                "priority": 4,
            },
            {
                "query": f"{niche} contrarian opinions debate",
                "rationale": "Opposing views for balance and originality",
                "source": "web",
                "priority": 3,
            },
            {
                "query": f"best {niche} videos 2026",
                "rationale": "Popular formats and patterns in the niche",
                "source": "youtube",
                "priority": 4,
            },
            {
                "query": f"{niche} what actually works",
                "rationale": "Real practitioner signals from video titles",
                "source": "youtube",
                "priority": 3,
            },
        ]
        return {
            "focus": (
                f"Verify and support the angle: {angle}. Prefer recent, "
                "independent sources, quantify claims where possible, and "
                "surface the strongest counterarguments."
            ),
            "queries": queries,
        }
