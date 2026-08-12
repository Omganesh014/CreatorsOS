"""edge-tts provider: mocked CLI tests (no network coverage).

``edge_tts_synthesize`` shells out to ``python -m edge_tts`` per line; the
mock replaces ``subprocess.run`` with a stub that writes a fake media file,
so the full chain (invocation shape, per-line files, probed durations,
failure semantics) is covered with zero network. A live smoke test runs
only when EDGE_TTS_LIVE=1 is set.
"""

import os
import subprocess
from pathlib import Path

import pytest

from app.pipeline.agents.tts import TtsAgent
from app.pipeline.base import validate_output
from app.pipeline.rendering import RenderError, edge_tts_synthesize


class _Proc:
    """Minimal subprocess.CompletedProcess stand-in."""

    def __init__(self, returncode: int = 0, stderr: str = "") -> None:
        self.returncode = returncode
        self.stdout = ""
        self.stderr = stderr


def _fake_run_writing_media(calls: list[list[str]]) -> None:
    """subprocess.run stub: edge-tts invocations write fake media bytes;
    anything else (ffmpeg concat) falls through to the real subprocess."""
    real_run = subprocess.run

    def fake_run(args: list[str], **_kwargs) -> _Proc:
        if "-m" in args and "edge_tts" in args:
            calls.append(args)
            after_flag = args.index("--write-media") + 1
            Path(args[after_flag]).write_bytes(b"ID3\x00" * 64)
            return _Proc()
        return real_run(args, **_kwargs)

    return fake_run


def test_edge_tts_synthesize_shapes_like_elevenlabs(tmp_path: Path, monkeypatch) -> None:
    """One mp3 per line with probed durations, mirroring elevenlabs_synthesize."""
    calls: list[list[str]] = []
    monkeypatch.setattr("subprocess.run", _fake_run_writing_media(calls))
    monkeypatch.setattr("app.pipeline.rendering.probe_duration", lambda _p: 1.5)

    downloaded = edge_tts_synthesize(
        ["First line", "Second, longer line."], tmp_path, "en-US-CustomNeural"
    )

    assert [(p.name, d) for p, d in downloaded] == [
        ("line_00.mp3", 1.5),
        ("line_01.mp3", 1.5),
    ]
    assert len(calls) == 2
    assert calls[0][1:5] == ["-m", "edge_tts", "--voice", "en-US-CustomNeural"]
    assert "--write-media" in calls[0]
    assert calls[0][calls[0].index("--text") + 1] == "First line"
    assert calls[1][calls[1].index("--text") + 1] == "Second, longer line."


def test_edge_tts_synthesize_failure_raises_render_error(tmp_path: Path, monkeypatch) -> None:
    def fail(_args: list[str], **_kwargs) -> _Proc:
        return _Proc(returncode=1, stderr="connection reset")

    monkeypatch.setattr("subprocess.run", fail)
    with pytest.raises(RenderError, match="edge-tts failed on line 0"):
        edge_tts_synthesize(["Hello"], tmp_path, "en-US-Voice")


def test_edge_tts_synthesize_empty_output_raises(tmp_path: Path, monkeypatch) -> None:
    def noop(_args: list[str], **_kwargs) -> _Proc:
        return _Proc()

    monkeypatch.setattr("subprocess.run", noop)
    with pytest.raises(RenderError, match="wrote no audio"):
        edge_tts_synthesize(["Hello"], tmp_path, "en-US-Voice")


def test_tts_agent_uses_edge_tts_when_no_elevenlabs_key(tmp_path: Path, monkeypatch) -> None:
    """Real-mode chain: no ElevenLabs key -> edge-tts, artifact + contract intact."""
    from pathlib import Path as _Path

    from app.config import get_settings

    monkeypatch.setattr(
        "app.config.get_settings",
        lambda: get_settings().model_copy(update={"elevenlabs_api_key": ""}),
    )

    def fake_concat(files: list[_Path], out_path: _Path) -> None:
        out_path.write_bytes(b"ID3\x00" * 64)

    calls: list[list[str]] = []
    monkeypatch.setattr("subprocess.run", _fake_run_writing_media(calls))
    monkeypatch.setattr("app.pipeline.rendering.probe_duration", lambda _p: 1.0)
    monkeypatch.setattr("app.pipeline.agents.tts.concat_audio", fake_concat)

    agent = TtsAgent()
    agent.run_id = "edge-tts-test-run"
    out = validate_output(
        "tts",
        agent.real(
            {"niche": "cooking", "style": "listicle"},
            {"voice": {"lines": [{"text": "One", "speaker": "n", "tone": "t"}]}},
        ),
    )
    assert out["source"] == "edge-tts"
    assert out["audio_url"] == "/media/runs/edge-tts-test-run/tts/narration.mp3"
    assert out["duration_s"] == 1.0
    assert len(calls) == 1


@pytest.mark.skipif(
    os.environ.get("EDGE_TTS_LIVE") != "1",
    reason="hit the real edge-tts service only when EDGE_TTS_LIVE=1",
)
def test_edge_tts_live_smoke(tmp_path: Path) -> None:
    """Optional: real edge-tts service exercised with a single short line."""
    downloaded = edge_tts_synthesize(
        ["Short live smoke test."], tmp_path, "en-US-ChristopherNeural"
    )
    path, duration = downloaded[0]
    assert path.exists() and path.stat().st_size > 1_000
    assert duration > 0
