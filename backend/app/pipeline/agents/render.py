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


def _subtitles_arg() -> str:
    """Bare SRT filename for the `subtitles` filter.

    The burn pass runs with ``cwd`` = the artifact dir, so Windows drive
    letters never reach ffmpeg's filter-arg parser (which mangles even
    escaped/quoted drive-colon paths).
    """
    return "subtitles=captions.srt"


class RenderAgent(Agent):
    name = "render"
    description = "Assembles scenes, narration and captions into the final MP4."
    input_keys = ("voice", "video", "tts", "footage")
    render_stage = True

    def _scene_video(self, clip: dict[str, Any], out_dir: Path, width: int, height: int) -> Path:
        """Trim/download a scene's source into a standalone MP4 of its duration."""
        duration = max(1, int(clip["duration_s"]))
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

    def _assemble(self, segments: list[Path], audio: Path | None, srt: Path | None,
                  out_path: Path) -> None:
        list_file = out_path.parent / "concat.txt"
        list_file.write_text(
            "".join(f"file '{p.as_posix()}'\n" for p in segments), encoding="utf-8"
        )
        assembly = out_path.parent / "assembly.mp4"
        run_ffmpeg(
            ["-f", "concat", "-safe", "0", "-i", str(list_file), "-c", "copy", str(assembly)]
        )

        args: list[str] = ["-i", str(assembly)]
        if audio is not None and audio.exists():
            args += ["-i", str(audio)]
        if srt is not None:
            args += ["-vf", _subtitles_arg()]
        args += [
            "-c:v", "libx264", "-preset", "veryfast",
            "-crf", "23", "-pix_fmt", "yuv420p",
        ]
        if audio is not None and audio.exists():
            args += ["-c:a", "aac", "-b:a", "128k", "-shortest"]
        args.append("video.mp4")
        # Run inside the artifact dir: `subtitles=captions.srt` and the
        # output filename stay relative, dodging drive-colon filter-arg bugs.
        run_ffmpeg(args, cwd=str(out_path.parent))

    def run(self, config: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        require_ffmpeg()
        settings = get_settings()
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
                self._scene_video(clip, out_dir, settings.render_width, settings.render_height)
            )
            self.report_progress(15 + round((i + 1) / len(clips) * 55))

        audio_path = _media_path(tts["audio_url"]) if tts.get("audio_url") else None
        if audio_path is not None and not audio_path.exists():
            logger.warning("render: audio track missing, assembling without narration")
            audio_path = None

        final = out_dir / "video.mp4"
        try:
            self._assemble(scene_files, audio_path, srt_path, final)
            captions = True
        except RenderError:
            logger.exception("render: caption burn failed; retrying without subtitles")
            scene_files = [p for p in (out_dir.glob("scene_*.mp4"))]
            self._assemble(sorted(scene_files), audio_path, None, final)
            captions = False
        self.report_progress(95)

        duration = probe_duration(str(final))
        if duration <= 0:
            raise RenderError("render produced an unreadable video (zero duration)")
        self.report_progress(100)
        return {
            "video_url": f"/media/runs/{self.run_id}/render/video.mp4",
            "duration_s": round(duration, 2),
            "width": settings.render_width,
            "height": settings.render_height,
            "captions": captions,
            "fps": 24,
            "captions_url": f"/media/runs/{self.run_id}/render/captions.srt",
        }

    def mock(self, config: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        return self.run(config, context)

    def real(self, config: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        return self.run(config, context)
