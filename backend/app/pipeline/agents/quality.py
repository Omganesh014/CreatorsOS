"""Quality agent: multi-dimension production gate over the full pipeline.

Scores eleven dimensions on 0..100, derives an overall score and a decision:

    score >= QUALITY_APPROVE_THRESHOLD (85)  -> "approve"
    70 <= score < 85                          -> "revise"
    score <  QUALITY_REVISE_THRESHOLD (70)    -> "regenerate"

``approved`` mirrors decision == "approve"; the orchestrator blocks upload
for anything else (content-policy gate), so quality is the production gate,
not just a guard.

Real-mode honesty (mock mode stays a deterministic demo): when the TTS
chain degraded to synthetic beeps or the footage agent produced only
generated stills, the affected dimensions are capped at 40 and an honest
``degradation`` entry is recorded; either entry forces "revise" so the run
cannot silently approve with degraded providers.
"""

from typing import Any

from app.pipeline.base import AGENT_OUTPUTS, Agent
from app.pipeline.prompts import QUALITY_DIMENSIONS

# Real-mode caps for degraded providers (plan: score <= 40 + forced revise).
DEGRADED_CAP = 40

VOICE_DIMENSION = "Voice quality"
VISUAL_DIMENSION = "Visual quality"


class QualityAgent(Agent):
    name = "quality"
    description = (
        "Scores the package across eleven production dimensions, derives an "
        "overall score and returns an approve/revise/regenerate decision."
    )
    input_keys = None
    prompt_version = "2.1"
    model_tier = "strong"

    def _decide(self, score: int) -> tuple[str, bool]:
        from app.config import get_settings

        settings = get_settings()
        if score >= settings.quality_approve_threshold:
            return "approve", True
        if score >= settings.quality_revise_threshold:
            return "revise", False
        return "regenerate", False

    def _apply_honesty(
        self,
        output: dict[str, Any],
        context: dict[str, Any],
    ) -> dict[str, Any]:
        """Real mode only: cap degraded dims, record providers, force revise.

        Mock mode never calls this — its deterministic demo still completes
        (the manifest separately records the synthetic providers honestly).
        """
        degradation: list[dict[str, Any]] = []

        tts = context.get("tts") if isinstance(context.get("tts"), dict) else {}
        footage = context.get("footage") if isinstance(context.get("footage"), dict) else {}
        clips = footage.get("clips") if isinstance(footage.get("clips"), list) else []

        if tts.get("source") == "synthetic":
            degradation.append(
                {
                    "component": "Voice",
                    "provider": "synthetic-beeps",
                    "reason": "TTS chain degraded to synthetic beep narration "
                    "(no ElevenLabs key, edge-tts unavailable).",
                }
            )

        if clips and all(c.get("source") == "generated" for c in clips):
            degradation.append(
                {
                    "component": "Visual",
                    "provider": "generated-stills",
                    "reason": "All scene footage was generated as gradient stills "
                    "(no Pexels footage available).",
                }
            )

        if not degradation:
            return output

        for dim in output["dimensions"]:
            if dim["name"] == VOICE_DIMENSION and tts.get("source") == "synthetic":
                dim["score"] = min(dim["score"], DEGRADED_CAP)
                dim["note"] = "capped by honesty rule (provider: synthetic-beeps)"
            if dim["name"] == VISUAL_DIMENSION and any(
                d["component"] == "Visual" for d in degradation
            ):
                dim["score"] = min(dim["score"], DEGRADED_CAP)
                dim["note"] = "capped by honesty rule (provider: generated-stills)"

        output["degradation"] = degradation
        output["decision"] = "revise"
        output["approved"] = False
        output["issues"] = [d["reason"] for d in degradation] + list(
            output.get("issues") or []
        )
        output["fixes"] = [
            "Add a real TTS provider (ElevenLabs/edge-tts) for narration.",
            "Add footage from a stock provider (Pexels) or real clips.",
        ] + list(output.get("fixes") or [])
        return output

    def real(self, config: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        if self.llm is None:
            raise RuntimeError(f"agent {self.name!r} has no LLM client in real mode")
        output = self.llm.json(
            self.real_prompt(config, context),
            schema=AGENT_OUTPUTS[self.name],
            model=self.llm.model_for(self.model_tier),
        )
        return self._apply_honesty(output, context)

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
                "Voice quality": 90,
                "Visual quality": 90,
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
                "Voice quality": 90,
                "Visual quality": 90,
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
            "degradation": [],
        }


def quality_dimension_names() -> list[str]:
    """The fixed dimensions the gate scores; kept in prompts.py so the prompt
    and the contract reference the same list."""
    return list(QUALITY_DIMENSIONS)
