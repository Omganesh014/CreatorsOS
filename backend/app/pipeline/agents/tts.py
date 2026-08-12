"""TTS agent: renders the narration lines into a single audio track.

Provider chain in real mode: ``ELEVENLABS_API_KEY`` -> edge-tts (free,
keyless, ``EDGE_TTS_VOICE``) -> synthetic beeps (stdlib tone narration).
Each provider mirrors the same per-line shape (one mp3/wav + probed
durations) so the output contract never changes. Mock mode is unchanged:
deterministic beep narration that still produces a playable track.
"""

import logging
from pathlib import Path
from typing import Any

from app.config import get_settings
from app.pipeline.base import Agent
from app.pipeline.rendering import (
    RenderError,
    artifact_dir,
    concat_audio,
    edge_tts_synthesize,
    elevenlabs_synthesize,
    run_ffmpeg,
    synthesize_narration,
)

logger = logging.getLogger(__name__)


class TtsAgent(Agent):
    name = "tts"
    description = "Synthesizes narration audio from the voice lines."
    input_keys = ("voice",)
    prompt_version = "1.1"
    # Render-stage agents write artifacts; result caching would return stale
    # file paths, so the orchestrator skips the cache for them.
    render_stage = True

    def _segments(
        self, texts: list[str], starts: list[float], durations: list[float]
    ) -> list[dict[str, Any]]:
        """Per-line caption timing: a line's captions linger through the gap
        until the next line starts (the audio track contains the gaps)."""
        ends = [
            starts[i + 1] if i < len(starts) - 1 else starts[i] + durations[i]
            for i in range(len(starts))
        ]
        return [
            {"index": i, "text": text, "start_s": start, "end_s": end}
            for i, (text, start, end) in enumerate(zip(texts, starts, ends, strict=True))
        ]

    def mock(self, config: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        texts = [line["text"] for line in context["voice"]["lines"]]
        out_dir = artifact_dir(self.run_id, self.name)
        audio_path = out_dir / "narration.wav"
        durations = synthesize_narration(texts, audio_path)
        starts: list[float] = []
        cursor = 0.0
        gap = 0.25
        for i, d in enumerate(durations):
            starts.append(cursor)
            cursor += d
            if i < len(durations) - 1:
                cursor += gap
        self.report_progress(100)
        return {
            "audio_url": f"/media/runs/{self.run_id}/tts/narration.wav",
            "duration_s": round(cursor, 2),
            "voice": f"synthetic-{get_settings().edge_tts_voice[:8]}",
            "source": "synthetic",
            "segments": self._segments(texts, starts, durations),
        }

    def _finalize(
        self,
        downloaded: list[tuple[Path, float]],
        source: str,
        voice: str,
        texts: list[str],
    ) -> dict[str, Any]:
        out_dir = artifact_dir(self.run_id, self.name)
        total = sum(d for _, d in downloaded)
        starts: list[float] = []
        cursor = 0.0
        for _, d in downloaded:
            starts.append(cursor)
            cursor += d
        self.report_progress(60)
        audio_path = out_dir / "narration.mp3"
        try:
            concat_audio([p for p, _ in downloaded], audio_path)
        except RenderError:
            logger.exception("tts: concat failed; using first track only")
            first = downloaded[0][0]
            run_ffmpeg(["-i", str(first), str(audio_path)])
        self.report_progress(100)
        durations = [d for _, d in downloaded]
        return {
            "audio_url": f"/media/runs/{self.run_id}/tts/narration.mp3",
            "duration_s": round(total, 2),
            "voice": voice,
            "source": source,
            "segments": self._segments(texts, starts, durations),
        }

    def real(self, config: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        settings = get_settings()
        texts = [line["text"] for line in context["voice"]["lines"]]
        out_dir = artifact_dir(self.run_id, self.name)

        if settings.elevenlabs_api_key:
            try:
                downloaded = elevenlabs_synthesize(
                    settings.elevenlabs_api_key, settings.elevenlabs_voice_id, texts, out_dir
                )
                return self._finalize(downloaded, "elevenlabs", settings.elevenlabs_voice_id, texts)
            except Exception as exc:  # noqa: BLE001 - any provider failure falls through
                logger.warning("tts: elevenlabs failed (%s); trying edge-tts", exc)

        try:
            downloaded = edge_tts_synthesize(texts, out_dir, settings.edge_tts_voice)
        except Exception as exc:  # noqa: BLE001 - network/CLI failures degrade to beeps
            logger.warning("tts: edge-tts failed (%s); falling back to synthetic beeps", exc)
            return self.mock(config, context)
        return self._finalize(downloaded, "edge-tts", settings.edge_tts_voice, texts)
