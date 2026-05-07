from __future__ import annotations

import math
import os
import signal
import subprocess
from pathlib import Path

from app.config import settings
from app.schemas.state import ValidationReport


class AudioValidator:
    """Inspect audio duration and RMS energy; rejects silence and unreadable files."""

    @staticmethod
    def validate(path: str | Path, *, generated_by: str = "unknown") -> ValidationReport:
        path = Path(path)
        blocking: list[str] = []
        warnings: list[str] = []
        metadata: dict = {"path": str(path), "generated_by": generated_by}

        if not path.exists():
            return ValidationReport(valid=False, blocking_errors=["Audio file does not exist."], metadata=metadata)
        size = path.stat().st_size
        metadata["bytes"] = size
        if size < 1024:
            blocking.append(f"Audio file too small ({size} bytes).")

        duration = AudioValidator._probe_duration(path)
        metadata["duration_seconds"] = duration
        if duration <= 0:
            blocking.append("Audio duration is zero or unreadable.")
        elif duration < 0.5:
            blocking.append(f"Audio too short ({duration:.2f}s).")

        rms = AudioValidator._measure_rms(path)
        metadata["rms"] = rms
        if rms is None:
            warnings.append("Could not measure RMS energy; ffmpeg decode may be unavailable.")
        elif rms < settings.audio_min_rms:
            blocking.append(f"Audio is silent or near-silent (RMS={rms:.6f}).")

        if generated_by.startswith("fallback") or generated_by == "silence":
            blocking.append(f"Audio provenance is not publishable: {generated_by}.")

        return ValidationReport(valid=not blocking, blocking_errors=blocking, warnings=warnings, metadata=metadata)

    @staticmethod
    def _probe_duration(path: Path) -> float:
        cmd = [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(path),
        ]
        try:
            stdout, _stderr = AudioValidator._run_capture(cmd, timeout=20, text=True)
            return float(stdout.strip() or 0.0)
        except Exception:
            return 0.0

    @staticmethod
    def _measure_rms(path: Path) -> float | None:
        # Decode to raw 16-bit PCM mono and compute RMS without external Python audio deps.
        cmd = [
            settings.ffmpeg_bin,
            "-v",
            "error",
            "-i",
            str(path),
            "-f",
            "s16le",
            "-acodec",
            "pcm_s16le",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-",
        ]
        try:
            raw, _stderr = AudioValidator._run_capture(cmd, timeout=30, text=False)
            if not raw:
                return 0.0
            total = 0
            count = 0
            for idx in range(0, len(raw) - 1, 2):
                sample = int.from_bytes(raw[idx : idx + 2], byteorder="little", signed=True)
                total += sample * sample
                count += 1
            if count == 0:
                return 0.0
            return math.sqrt(total / count) / 32768.0
        except Exception:
            return None

    @staticmethod
    def _run_capture(cmd: list[str], *, timeout: int, text: bool):
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=text,
            start_new_session=True,
        )
        try:
            stdout, stderr = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except Exception:
                proc.kill()
            stdout, stderr = proc.communicate()
            raise TimeoutError(f"Audio inspection command timed out: {cmd[0]}") from exc
        if proc.returncode != 0:
            raise RuntimeError(f"Audio inspection command failed: {stderr}")
        return stdout, stderr
