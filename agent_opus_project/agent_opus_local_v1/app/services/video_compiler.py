from __future__ import annotations

from pathlib import Path
from typing import List

from app.config import settings
from app.utils.ffmpeg import run_ffmpeg, safe_concat_file
from app.utils.security import ensure_inside_root


class VideoCompiler:
    """FFmpeg compiler with strict timeout, safe concat, and bounded threads."""

    def __init__(self) -> None:
        self.ffmpeg = settings.ffmpeg_bin

    def image_audio_to_clip(self, image_path: str, audio_path: str, output_path: str, *, job_dir: str | None = None) -> str:
        out = Path(output_path)
        job_root = Path(job_dir or out.parent)
        out.parent.mkdir(parents=True, exist_ok=True)
        ensure_inside_root(out, job_root)
        ensure_inside_root(image_path, job_root)
        ensure_inside_root(audio_path, job_root)

        cmd = [
            self.ffmpeg,
            "-y",
            "-threads",
            str(settings.ffmpeg_threads),
            "-loop",
            "1",
            "-i",
            str(image_path),
            "-i",
            str(audio_path),
            "-c:v",
            "libx264",
            "-tune",
            "stillimage",
            "-c:a",
            "aac",
            "-pix_fmt",
            "yuv420p",
            "-shortest",
            str(out),
        ]
        run_ffmpeg(cmd, job_dir=job_root, label=f"clip_{out.stem}")
        return str(out)

    def concat_clips(self, clip_paths: List[str], output_path: str, *, job_dir: str | None = None) -> str:
        out = Path(output_path)
        job_root = Path(job_dir or out.parent)
        out.parent.mkdir(parents=True, exist_ok=True)
        ensure_inside_root(out, job_root)

        list_file = safe_concat_file(clip_paths, out.parent / "concat.txt", job_dir=job_root)

        cmd = [
            self.ffmpeg,
            "-y",
            "-threads",
            str(settings.ffmpeg_threads),
            "-f",
            "concat",
            "-safe",
            "1",
            "-i",
            str(list_file),
            "-c",
            "copy",
            str(out),
        ]
        run_ffmpeg(cmd, job_dir=job_root, label="concat")
        return str(out)
