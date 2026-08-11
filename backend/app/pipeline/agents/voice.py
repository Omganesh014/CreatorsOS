"""Voice agent: narration lines and delivery style from the script."""

from typing import Any

from app.pipeline.base import Agent


class VoiceAgent(Agent):
    name = "voice"
    description = "Splits the script into narrator lines with tone and delivery style."
    input_keys = ("script",)

    def mock(self, config: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        script = context["script"]
        lines = [
            {"text": script["hook"], "speaker": "narrator", "tone": "energetic"},
            {"text": script["sections"][0]["body"], "speaker": "narrator", "tone": "informative"},
            {
                "text": " ".join(section["body"] for section in script["sections"][1:]),
                "speaker": "narrator",
                "tone": "confident",
            },
            {"text": script["cta"], "speaker": "narrator", "tone": "friendly"},
        ]
        return {
            "lines": lines,
            "narrator_style": "clear, warm, conversational pacing",
        }
