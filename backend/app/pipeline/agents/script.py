"""Script agent: writes the full video script from the accumulated context."""

from typing import Any

from app.pipeline.base import Agent


class ScriptAgent(Agent):
    name = "script"
    description = "Writes the video script: hook, sections, and call to action."
    input_keys = ("trend", "research", "competitor")
    model_tier = "strong"

    def mock(self, config: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        tre = context["trend"]
        res = context["research"]
        comp = context["competitor"]
        title = f"{tre['angle']} — the facts"
        sections = [
            {
                "heading": "The hook",
                "body": res["summary"],
            },
            {
                "heading": "What the data says",
                "body": " ".join(fact["claim"] for fact in res["facts"]),
            },
            {
                "heading": "Where competitors miss",
                "body": comp["differentiator"],
            },
            {
                "heading": "Your first step today",
                "body": (
                    f"Pick one idea from {config['niche']} and ship a 60-second "
                    f"test before you commit to the full {config['length_minutes']}-minute video."
                ),
            },
        ]
        return {
            "title": title,
            "sections": sections,
            "hook": f"Everyone is doing {config['niche']} wrong. Here is what works.",
            "cta": "Subscribe and turn on notifications for the next breakdown.",
        }
