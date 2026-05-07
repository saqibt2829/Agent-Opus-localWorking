from __future__ import annotations

import subprocess
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from app.services.validators.audio import AudioValidator
from app.utils.ffmpeg import run_ffmpeg


class HangingProcess:
    pid = 999999
    returncode = None

    def communicate(self, timeout=None):
        raise subprocess.TimeoutExpired(cmd="ffmpeg", timeout=timeout)

    def kill(self):
        return None


def test_ffmpeg_timeout_hard_fails_and_logs(tmp_path: Path):
    with patch("subprocess.Popen", return_value=HangingProcess()), patch("os.killpg"):
        with pytest.raises(TimeoutError):
            run_ffmpeg(["ffmpeg", "-version"], job_dir=tmp_path, label="timeout_test", timeout=1)
    assert (tmp_path / "logs" / "ffmpeg_timeout_test.stderr.log").exists()


def test_audio_validator_rejects_missing_file(tmp_path: Path):
    result = AudioValidator.validate(tmp_path / "missing.mp3", generated_by="google_tts")
    assert not result.valid
    assert result.blocking_errors

from app.utils.ffmpeg import safe_concat_file


def test_safe_concat_rejects_quote_injection(tmp_path: Path):
    job_dir = tmp_path / "job_abcdef1234"
    job_dir.mkdir()
    bad = job_dir / "bad'clip.mp4"
    bad.write_bytes(b"fake")
    with pytest.raises(ValueError):
        safe_concat_file([str(bad)], job_dir / "concat.txt", job_dir=job_dir)


def test_safe_concat_rejects_path_escape(tmp_path: Path):
    job_dir = tmp_path / "job_abcdef1234"
    job_dir.mkdir()
    outside = tmp_path / "outside.mp4"
    outside.write_bytes(b"fake")
    with pytest.raises(Exception):
        safe_concat_file([str(outside)], job_dir / "concat.txt", job_dir=job_dir)
