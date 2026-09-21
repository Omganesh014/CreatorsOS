"""Shared machinery for the render-stage agents (tts / footage / render).

These agents are *tool* agents: they do not call the LLM. They synthesize
or fetch media, cut it to length, and assemble a final MP4 with burned-in
captions. Everything degrades gracefully:

- no ``ELEVENLABS_API_KEY``  -> synthetic tone narration (still playable)
- no ``PEXELS_API_KEY``      -> generated scene stills
- no ffmpeg                  -> render agents fail with a clear message
"""

import math
import shutil
import subprocess
import wave
from pathlib import Path
from typing import Any

from app.config import get_settings

WAV_RATE = 22050
WAV_CHANNELS = 1
WAV_WIDTH = 2

SRT_ESCAPES = str.maketrans({"}": "}}", "{": "{{"})
SRT_NEWLINES = str.maketrans({"\r": " ", "\n": " "})


class RenderError(RuntimeError):
    """Raised when a render-stage agent cannot produce its artifact."""


def require_ffmpeg() -> None:
    if shutil.which("ffmpeg") is None:
        raise RenderError(
            "ffmpeg not found on PATH — required to assemble the final video"
        )


def artifact_dir(run_id: str, agent: str) -> Path:
    """Absolute directory a render-stage agent writes its artifacts into."""
    root = Path(get_settings().media_dir) / "runs" / run_id / agent
    root.mkdir(parents=True, exist_ok=True)
    return root


def run_ffmpeg(args: list[str], cwd: str | None = None) -> None:
    """Run ffmpeg with a generous timeout; raise RenderError on failure."""
    require_ffmpeg()
    proc = subprocess.run(
        ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *args],
        capture_output=True,
        text=True,
        timeout=get_settings().agent_timeout_s,
        cwd=cwd,
    )
    if proc.returncode != 0:
        raise RenderError(f"ffmpeg failed: {proc.stderr.strip()[:500]}")


def probe_duration(path: str) -> float:
    """Seconds of a media file via ffprobe (falls back to 0 on failure)."""
    require_ffmpeg()
    proc = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            path,
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    if proc.returncode != 0:
        return 0.0
    try:
        return float(proc.stdout.strip())
    except ValueError:
        return 0.0


# ---------------------------------------------------------------- TTS (mock)
def _line_duration_s(text: str) -> float:
    """Deterministic per-line timing heuristic (chars * ~60ms + pause)."""
    return max(0.8, len(text) * 0.06 + 0.35)


def _sine_chunk(seconds: float, freq: float, volume: float) -> bytes:
    """One mono 16-bit PCM chunk of a sine tone at ``freq`` Hz."""
    frames = int(seconds * WAV_RATE)
    out = bytearray()
    for i in range(frames):
        sample = int(volume * 32767 * math.sin(2 * math.pi * freq * i / WAV_RATE))
        out += sample.to_bytes(WAV_WIDTH, "little", signed=True)
    return bytes(out)


def synthesize_narration(lines: list[str], out_path: Path) -> list[float]:
    """Write a playable WAV of tone narration with a gap between lines.

    Returns per-line durations in seconds (used for caption timing). Pure
    stdlib, so mock mode never needs network or ffmpeg for the audio track.
    """
    durations = [_line_duration_s(text) for text in lines]
    gap = 0.25
    with wave.open(str(out_path), "wb") as wav:
        wav.setnchannels(WAV_CHANNELS)
        wav.setsampwidth(WAV_WIDTH)
        wav.setframerate(WAV_RATE)
        for i, (_, seconds) in enumerate(zip(lines, durations, strict=True)):
            base = 220 + (i % 5) * 40  # rising pitch per line keeps it audible
            wav.writeframes(_sine_chunk(seconds, base, 0.35))
            if i < len(lines) - 1:
                wav.writeframes(_sine_chunk(gap, 0, 0.0))
    return durations


# ------------------------------------------------------------- TTS (ElevenLabs)
def elevenlabs_synthesize(
    api_key: str,
    voice_id: str,
    lines: list[str],
    out_dir: Path,
) -> list[tuple[Path, float]]:
    """Synthesize each line to an mp3 and return (path, duration_s) pairs.

    One request per line so a single long script never exceeds ElevenLabs'
    per-request character limits; the render stage concatenates the files.
    """
    import httpx

    headers = {"xi-api-key": api_key}
    url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}"
    downloaded: list[tuple[Path, float]] = []
    with httpx.Client(timeout=120) as client:
        for i, text in enumerate(lines):
            resp = client.post(
                url,
                headers=headers,
                json={"text": text, "model_id": "eleven_multilingual_v2"},
            )
            if resp.status_code != 200:
                raise RenderError(
                    f"elevenlabs error {resp.status_code}: {resp.text[:200]}"
                )
            path = out_dir / f"line_{i:02d}.mp3"
            path.write_bytes(resp.content)
            downloaded.append((path, probe_duration(str(path))))
    return downloaded


def concat_audio(files: list[Path], out_path: Path) -> None:
    """Concatenate same-codec audio files into one track."""
    list_file = out_path.parent / "concat.txt"
    list_file.write_text(
        "".join(f"file '{p.as_posix()}'\n" for p in files), encoding="utf-8"
    )
    run_ffmpeg(["-f", "concat", "-safe", "0", "-i", str(list_file), "-c", "copy", str(out_path)])


# ------------------------------------------------------------------- frames
def sample_frames(
    video_path: Path,
    out_dir: Path,
    times: list[float],
) -> list[tuple[float, Path]]:
    """Extract one PNG frame per timestamp (fast-seek before input).

    Returns ``(t, path)`` pairs for the times that actually rendered;
    failures and out-of-range timestamps are skipped, not fatal.
    """
    samples: list[tuple[float, Path]] = []
    for t in times:
        out = out_dir / f"frame_{t:g}s.png"
        try:
            run_ffmpeg(["-ss", str(t), "-i", str(video_path), "-frames:v", "1", str(out)])
        except RenderError:
            continue
        if out.exists() and out.stat().st_size > 0:
            samples.append((t, out))
    return samples


# --------------------------------------------------------- TTS (edge-tts)
def edge_tts_synthesize(
    lines: list[str],
    out_dir: Path,
    voice: str,
) -> list[tuple[Path, float]]:
    """Synthesize each line through Microsoft Edge TTS (free, keyless).

    Mirrors ``elevenlabs_synthesize``: one mp3 per line plus probed
    durations, so the TTS chain in ``TtsAgent`` is provider-agnostic.

    Runs ``python -m edge_tts`` per line in a subprocess: the CLI ships
    with the ``edge-tts`` package, and the subprocess isolates its async
    client from the worker's event loop. Raises ``RenderError`` when a line
    fails so the caller can fall through to the next provider.
    """
    import subprocess as _sp
    import sys

    downloaded: list[tuple[Path, float]] = []
    for i, text in enumerate(lines):
        path = out_dir / f"line_{i:02d}.mp3"
        proc = _sp.run(
            [
                sys.executable,
                "-m",
                "edge_tts",
                "--voice",
                voice,
                "--text",
                text,
                "--write-media",
                str(path),
            ],
            capture_output=True,
            text=True,
            timeout=get_settings().agent_timeout_s,
        )
        if proc.returncode != 0:
            raise RenderError(
                f"edge-tts failed on line {i}: {proc.stderr.strip()[:300]}"
            )
        if not path.exists() or path.stat().st_size == 0:
            raise RenderError(f"edge-tts wrote no audio for line {i}")
        downloaded.append((path, probe_duration(str(path))))
    return downloaded


# -------------------------------------------------------------------- stills
def generate_scene_still(
    scene: dict[str, Any],
    out_path: Path,
    width: int,
    height: int,
    caption: str = "",
) -> None:
    """A gradient still with the scene heading + first visuals as text."""
    from PIL import Image, ImageDraw

    top = (30, 40, 90) if scene.get("description") else (90, 40, 30)
    bottom = (120, 90, 60)
    img = Image.new("RGB", (width, height), top)
    draw = ImageDraw.Draw(img)
    for y in range(height):
        t = y / max(1, height - 1)
        color = tuple(int(top[c] * (1 - t) + bottom[c] * t) for c in range(3))
        draw.line([(0, y), (width, y)], fill=color)

    def _text(draw_fn: Any, xy: tuple[int, int], text: str, size: int, fill: str) -> None:
        try:
            from PIL import ImageFont

            font = ImageFont.truetype("DejaVuSans-Bold.ttf", size)
        except Exception:  # noqa: BLE001 - fall back to the bitmap default
            try:
                font = ImageFont.load_default(size=size)
            except TypeError:
                font = ImageFont.load_default()
        draw_fn(xy, text, font=font, fill=fill)

    heading = caption or (scene.get("description") or "Scene")[:60]
    _text(draw.text, (40, int(height * 0.32)), heading, 46, "#ffffff")
    visuals = scene.get("visuals") or []
    for i, visual in enumerate(visuals[:3]):
        _text(draw.text, (40, int(height * 0.45) + i * 34), f"• {visual}", 22, "#e8e8e8")
    img.save(out_path)


# -------------------------------------------------------------------- captions
def build_srt(segments: list[dict[str, Any]], out_path: Path) -> None:
    """Write an SRT file from {index, text, start_s, end_s} segments."""
    def _fmt(seconds: float) -> str:
        ms = int(round(seconds * 1000))
        h, ms = divmod(ms, 3_600_000)
        m, ms = divmod(ms, 60_000)
        s, ms = divmod(ms, 1000)
        return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

    lines: list[str] = []
    for i, seg in enumerate(segments, start=1):
        text = "".join(ch for ch in seg["text"] if ch >= " ")[:180]
        lines.append(str(i))
        lines.append(f"{_fmt(seg['start_s'])} --> {_fmt(seg['end_s'])}")
        lines.append(text.translate(SRT_ESCAPES).translate(SRT_NEWLINES))
        lines.append("")
    out_path.write_text("\n".join(lines), encoding="utf-8")


# ----------------------------------------------------------- background music
def generate_ambient_music(duration_s: float, out_path: Path) -> Path:
    """Generate a gentle ambient chord progression WAV for background music.

    Pure stdlib, zero external network calls.
    """
    total_samples = int(max(2.0, duration_s) * WAV_RATE)
    # Soft harmonic progression
    freqs = [174.61, 220.00, 261.63, 329.63]
    with wave.open(str(out_path), "wb") as wav:
        wav.setnchannels(WAV_CHANNELS)
        wav.setsampwidth(WAV_WIDTH)
        wav.setframerate(WAV_RATE)
        chunk = bytearray()
        for i in range(total_samples):
            t = i / WAV_RATE
            val = sum(math.sin(2 * math.pi * f * t) for f in freqs) / len(freqs)
            sample = int(0.18 * 32767 * val)
            chunk += sample.to_bytes(WAV_WIDTH, "little", signed=True)
            if len(chunk) >= 8192:
                wav.writeframes(bytes(chunk))
                chunk.clear()
        if chunk:
            wav.writeframes(bytes(chunk))
    return out_path

