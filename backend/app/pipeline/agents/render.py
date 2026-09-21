"""Render agent: assembles the final video (scenes + narration + captions).

Pipeline: build one trimmed MP4 per scene (real footage or generated
still), concat the video track, then burn the SRT captions on top and mux
the narration audio. FFmpeg only, no LLM involvement.
"""

import logging
from pathlib import Path
from typing import Any

from app.config import get_settings
from app.pipeline.base import Agent
from app.pipeline.rendering import (
    RenderError,
    artifact_dir,
    build_srt,
    probe_duration,
    require_ffmpeg,
    run_ffmpeg,
)

logger = logging.getLogger(__name__)


def _media_path(url: str) -> Path:
    """Resolve a /media/... URL to a local file under media_dir."""
    root = Path(get_settings().media_dir)
    rel = url[len("/media/"):]
    return (root / rel).resolve()


def _subtitles_arg(settings: Any | None = None) -> str:
    """Bare SRT filename for the `subtitles` filter with optional custom styling.

    The burn pass runs with ``cwd`` = the artifact dir, so Windows drive
    letters never reach ffmpeg's filter-arg parser (which mangles even
    escaped/quoted drive-colon paths).
    """
    if settings is None:
        return "subtitles=captions.srt"
    size = getattr(settings, "caption_font_size", 24)
    color = getattr(settings, "caption_font_color", "&H00FFFFFF")
    outline = getattr(settings, "caption_outline_color", "&H00000000")
    width = getattr(settings, "caption_outline_width", 2)
    align = getattr(settings, "caption_alignment", 2)
    style = (
        f"FontSize={size},PrimaryColour={color},"
        f"OutlineColour={outline},Outline={width},Alignment={align}"
    )
    return f"subtitles=captions.srt:force_style='{style}'"


class RenderAgent(Agent):
    name = "render"
    description = "Assembles scenes, narration and captions into the final MP4."
    input_keys = ("voice", "video", "tts", "footage")
    render_stage = True

    def _scene_video(self, clip: dict[str, Any], out_dir: Path, width: int, height: int) -> Path:
        """Trim/download a scene's source into a standalone MP4 of its duration."""
        duration = max(1.0, round(float(clip["duration_s"]), 3))
        out = out_dir / f"scene_{clip['index']:02d}.mp4"
        src_path = _media_path(clip["url"])
        if not src_path.exists():
            raise RenderError(f"footage source missing: {src_path}")
        scale = (
            f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,format=yuv420p"
        )
        if src_path.suffix in (".png", ".jpg", ".jpeg"):
            run_ffmpeg(
                [
                    "-loop", "1", "-t", str(duration), "-i", str(src_path),
                    "-vf", scale, "-r", "24",
                    "-c:v", "libx264", "-preset", "veryfast", str(out),
                ]
            )
        else:
            run_ffmpeg(
                [
                    "-i", str(src_path),
                    "-t", str(duration),
                    "-vf", scale, "-r", "24",
                    "-c:v", "libx264", "-preset", "veryfast", "-an", str(out),
                ]
            )
        return out

    def _assemble(
        self,
        segments: list[Path],
        audio: Path | None,
        srt: Path | None,
        out_path: Path,
        bg_music: Path | None = None,
        settings: Any | None = None,
    ) -> None:
        list_file = out_path.parent / "concat.txt"
        list_file.write_text(
            "".join(f"file '{p.as_posix()}'\n" for p in segments), encoding="utf-8"
        )
        assembly = out_path.parent / "assembly.mp4"
        run_ffmpeg(
            ["-f", "concat", "-safe", "0", "-i", str(list_file), "-c", "copy", str(assembly)]
        )

        args: list[str] = ["-i", str(assembly)]
        has_narration = audio is not None and audio.exists()
        has_bg_music = bg_music is not None and bg_music.exists()
        bg_vol = getattr(settings, "bg_music_volume", 0.12) if settings else 0.12

        if has_narration and has_bg_music:
            args += ["-i", str(audio), "-i", str(bg_music)]
            if srt is not None:
                v_filter = f"[0:v]{_subtitles_arg(settings)}[vout];"
                map_v = "[vout]"
            else:
                v_filter = ""
                map_v = "0:v"
            filter_complex = (
                f"{v_filter}"
                f"[1:a]volume=1.0[narration];"
                f"[2:a]aloop=loop=-1:size=2e+09,volume={bg_vol}[music];"
                f"[narration][music]amix=inputs=2:duration=first:dropout_transition=2[aout]"
            )
            args += [
                "-filter_complex", filter_complex,
                "-map", map_v,
                "-map", "[aout]",
                "-c:v", "libx264", "-preset", "veryfast",
                "-crf", "23", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "128k", "-shortest",
            ]
        else:
            if has_narration:
                args += ["-i", str(audio)]
            elif has_bg_music:
                args += ["-i", str(bg_music)]
            if srt is not None:
                args += ["-vf", _subtitles_arg(settings)]
            args += [
                "-c:v", "libx264", "-preset", "veryfast",
                "-crf", "23", "-pix_fmt", "yuv420p",
            ]
            if has_narration or has_bg_music:
                args += ["-c:a", "aac", "-b:a", "128k", "-shortest"]

        args.append("video.mp4")
        # Run inside the artifact dir: `subtitles=captions.srt` and the
        # output filename stay relative, dodging drive-colon filter-arg bugs.
        run_ffmpeg(args, cwd=str(out_path.parent))

    def run(self, config: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        require_ffmpeg()
        settings = get_settings()
        width, height = settings.effective_render_dimensions
        out_dir = artifact_dir(self.run_id, self.name)
        tts = context["tts"]
        footage = context["footage"]

        srt_path = out_dir / "captions.srt"
        build_srt(tts["segments"], srt_path)
        self.report_progress(10)

        scene_files: list[Path] = []
        clips = footage["clips"]
        for i, clip in enumerate(clips):
            scene_files.append(
                self._scene_video(clip, out_dir, width, height)
            )
            self.report_progress(15 + round((i + 1) / len(clips) * 55))

        audio_path = _media_path(tts["audio_url"]) if tts.get("audio_url") else None
        if audio_path is not None and not audio_path.exists():
            logger.warning("render: audio track missing, assembling without narration")
            audio_path = None

        bg_music_path = None
        if settings.bg_music_enabled:
            from app.pipeline.rendering import generate_ambient_music
            if settings.bg_music_path and Path(settings.bg_music_path).exists():
                bg_music_path = Path(settings.bg_music_path)
            else:
                music_file = out_dir / "bg_music.wav"
                duration = float(tts.get("duration_s") or 10.0)
                generate_ambient_music(duration, music_file)
                bg_music_path = music_file

        final = out_dir / "video.mp4"
        try:
            self._assemble(
                scene_files, audio_path, srt_path, final,
                bg_music=bg_music_path, settings=settings,
            )
            captions = True
        except RenderError:
            logger.exception("render: caption burn failed; retrying without subtitles")
            scene_files = [p for p in (out_dir.glob("scene_*.mp4"))]
            self._assemble(
                sorted(scene_files), audio_path, None, final,
                bg_music=None, settings=settings,
            )
            captions = False
        self.report_progress(95)

        duration = probe_duration(str(final))
        if duration <= 0:
            raise RenderError("render produced an unreadable video (zero duration)")
        self.report_progress(100)
        return {
            "video_url": f"/media/runs/{self.run_id}/render/video.mp4",
            "duration_s": round(duration, 2),
            "width": width,
            "height": height,
            "captions": captions,
            "fps": 24,
            "captions_url": f"/media/runs/{self.run_id}/render/captions.srt",
        }

    def mock(self, config: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        return self.run(config, context)

    def real(self, config: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        return self.run(config, context)
