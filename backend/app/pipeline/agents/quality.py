"""Quality agent: self-review of the accumulated pipeline output."""

from typing import Any

from app.pipeline.base import Agent


class QualityAgent(Agent):
    name = "quality"
    description = "Reviews accumulated outputs against a checklist and approves or rejects."
    input_keys = None

    def mock(self, config: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        issues = ["A competitor claim lacks a dedicated source in the visuals."]
        fixes = ["Add a source card during the 'Where competitors miss' scene."]
        return {
            "score": 9,
            "issues": issues,
            "fixes": fixes,
            "approved": True,
        }
