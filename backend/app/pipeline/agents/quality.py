"""Quality agent: multi-dimension production gate over the full pipeline.

Scores nine dimensions on 0..100, derives an overall score and a decision:

    score >= QUALITY_APPROVE_THRESHOLD (85)  -> "approve"
    70 <= score < 85                          -> "revise"
    score <  QUALITY_REVISE_THRESHOLD (70)    -> "regenerate"

``approved`` mirrors decision == "approve"; the orchestrator blocks upload
for anything else (content-policy gate), so quality is the production gate,
not just a guard.
"""

from typing import Any

from app.pipeline.base import Agent
from app.pipeline.prompts import QUALITY_DIMENSIONS


class QualityAgent(Agent):
    name = "quality"
    description = (
        "Scores the package across nine production dimensions, derives an "
        "overall score and returns an approve/revise/regenerate decision."
    )
    input_keys = None
    prompt_version = "2.0"
    model_tier = "strong"

    def _decide(self, score: int) -> tuple[str, bool]:
        from app.config import get_settings

        settings = get_settings()
        if score >= settings.quality_approve_threshold:
            return "approve", True
        if score >= settings.quality_revise_threshold:
            return "revise", False
        return "regenerate", False

    def mock(self, config: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        style = config["style"]
        issues = ["A competitor claim lacks a dedicated source card in the visuals."]
        fixes = ["Add a source card during the 'Where competitors miss' scene."]
        if style == "educational":
            scores = {
                "Accuracy": 92,
                "Research quality": 88,
                "Hook": 91,
                "Retention potential": 84,
                "Originality": 79,
                "SEO": 93,
                "Policy safety": 100,
                "Citation quality": 90,
                "Thumbnail appeal": 86,
            }
            issues = []
            fixes = []
        else:
            scores = {
                "Accuracy": 88,
                "Research quality": 82,
                "Hook": 93,
                "Retention potential": 86,
                "Originality": 81,
                "SEO": 90,
                "Policy safety": 100,
                "Citation quality": 85,
                "Thumbnail appeal": 84,
            }
        overall = round(sum(scores.values()) / len(scores))
        decision, approved = self._decide(overall)
        return {
            "dimensions": [{"name": k, "score": v} for k, v in scores.items()],
            "score": overall,
            "decision": decision,
            "issues": issues,
            "fixes": fixes,
            "approved": approved,
        }


def quality_dimension_names() -> list[str]:
    """The fixed dimensions the gate scores; kept in prompts.py so the prompt
    and the contract reference the same list."""
    return list(QUALITY_DIMENSIONS)
