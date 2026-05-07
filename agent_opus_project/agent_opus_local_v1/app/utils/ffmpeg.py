"""Safe FFmpeg subprocess utilities.

This module protects the local Agent Opus pipeline from FFmpeg hangs,
zombie processes, unsafe concat paths, and missing stderr diagnostics.
"""

from __future__ import annotations

import os
import signal
import stat
import subprocess
from pathlib import Path
from typing import Iterable

from app.config import settings
from app.utils.resource_gate import global_resource_gate


class FFmpegExecutionError(RuntimeError):
    """Raised when FFmpeg exits with a non-zero status."""


def _write_log(log_path: Path | None, content: str) -> None:
    """Write FFmpeg stdout/stderr diagnostic logs if a job log path exists.

    Writes the primary log path and a backward-compatible .stderr.log file
    because older tests/modules expect FFmpeg stderr logs with that suffix.
    """
    if log_path is None:
        return

    log_path.parent.mkdir(parents=True, exist_ok=True)
    payload = content or ""

    # Primary current log format.
    log_path.write_text(payload, encoding="utf-8")

    # Backward-compatible stderr log format:
    # ffmpeg_timeout_test.log -> ffmpeg_timeout_test.stderr.log
    if log_path.name.endswith(".log") and not log_path.name.endswith(".stderr.log"):
        stderr_path = log_path.with_name(log_path.stem + ".stderr.log")
        stderr_path.write_text(payload, encoding="utf-8")


def _assert_safe_concat_rel(rel: str) -> None:
    """Reject unsafe concat paths before writing FFmpeg concat files."""
    if not rel:
        raise ValueError("Unsafe concat path: empty path")

    if rel.startswith("/") or rel.startswith("\\"):
        raise ValueError(f"Unsafe concat path: {rel}")

    parts = Path(rel).parts
    if ".." in parts:
        raise ValueError(f"Unsafe concat path traversal: {rel}")

    forbidden = {"\n", "\r", "\x00", "'", '"'}
    if any(ch in rel for ch in forbidden):
        raise ValueError(f"Unsafe concat path contains control/quote characters: {rel!r}")

    lowered = rel.lower()
    if lowered.startswith(("file:", "http:", "https:", "ftp:")):
        raise ValueError(f"Unsafe concat protocol path: {rel}")


def run_ffmpeg(
    cmd: list[str],
    job_dir: str | Path | None = None,
    label: str = "ffmpeg",
    timeout: int | None = None,
) -> tuple[str, str]:
    """Run FFmpeg safely with timeout, process-group cleanup, and stderr logging.

    Returns:
        tuple[str, str]: stdout and stderr.

    Raises:
        TimeoutError: if FFmpeg exceeds the timeout.
        FFmpegExecutionError: if FFmpeg exits with a non-zero code.
    """
    timeout = timeout or settings.ffmpeg_timeout_seconds

    job_root = Path(job_dir) if job_dir is not None else None
    log_path = None
    if job_root is not None:
        log_path = job_root / "logs" / f"ffmpeg_{label}.log"

    def _execute() -> tuple[str, str]:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            stdin=subprocess.DEVNULL,
            text=True,
            start_new_session=True,
        )

        try:
            stdout, stderr = proc.communicate(timeout=timeout)

        except subprocess.TimeoutExpired as exc:
            # Kill the whole process group, not only the parent process.
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except Exception:
                proc.kill()

            try:
                stdout, stderr = proc.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                stdout, stderr = "", ""

            combined = (
                f"FFmpeg timed out after {timeout}s.\n"
                f"STDOUT:\n{stdout}\n"
                f"STDERR:\n{stderr}"
            )
            _write_log(log_path, combined)
            raise TimeoutError(
                f"FFmpeg timeout in {label}. stderr tail: {(stderr or '')[-1200:]}"
            ) from exc

        if proc.returncode != 0:
            combined = (
                f"FFmpeg failed with code {proc.returncode}.\n"
                f"STDOUT:\n{stdout}\n"
                f"STDERR:\n{stderr}"
            )
            _write_log(log_path, combined)
            raise FFmpegExecutionError(
                f"FFmpeg failed in {label}. stderr tail: {(stderr or '')[-1200:]}"
            )

        if stderr:
            _write_log(log_path, stderr)

        return stdout or "", stderr or ""

    return global_resource_gate.run_heavy_sync("ffmpeg", _execute)


def write_concat_file(
    paths: Iterable[str | Path],
    job_dir: str | Path,
    filename: str = "concat.txt",
) -> Path:
    """Create a safe FFmpeg concat file using relative paths inside job_dir."""
    job_root = Path(job_dir).resolve()
    concat_path = job_root / filename
    concat_path.parent.mkdir(parents=True, exist_ok=True)

    lines: list[str] = []

    for raw_path in paths:
        path = Path(raw_path).resolve()

        try:
            rel = path.relative_to(job_root)
        except ValueError as exc:
            raise ValueError(f"Concat path escapes job root: {path}") from exc

        rel_text = rel.as_posix()
        _assert_safe_concat_rel(rel_text)
        lines.append(f"file '{rel_text}'")

    if concat_path.exists():
        concat_path.chmod(stat.S_IWRITE | stat.S_IREAD)
        concat_path.unlink()

    concat_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    try:
        concat_path.chmod(stat.S_IREAD)
    except Exception:
        pass

    return concat_path


# Backward-compatible alias if other modules/tests use this older name.
create_safe_concat_file = write_concat_file

def safe_concat_file(*args, **kwargs) -> Path:
    """Backward-compatible wrapper for older imports/tests.

    Supports both common call styles:
    - safe_concat_file(paths, job_dir)
    - safe_concat_file(job_dir, paths)
    - safe_concat_file(paths=[...], job_dir=...)
    """
    filename = kwargs.pop("filename", "concat.txt")
    paths = kwargs.pop("paths", None)
    job_dir = kwargs.pop("job_dir", None)

    if kwargs:
        raise TypeError(f"Unexpected keyword arguments: {sorted(kwargs)}")

    if len(args) == 2:
        first, second = args

        # If first argument looks like an existing directory and second is paths,
        # treat it as safe_concat_file(job_dir, paths).
        first_path = Path(first) if isinstance(first, (str, Path)) else None
        if first_path is not None and first_path.exists() and first_path.is_dir():
            job_dir = first
            paths = second
        else:
            paths = first
            job_dir = second

    elif len(args) == 1:
        if paths is None:
            paths = args[0]
        elif job_dir is None:
            job_dir = args[0]
    elif len(args) > 2:
        raise TypeError("safe_concat_file accepts at most 2 positional arguments")

    if paths is None or job_dir is None:
        raise TypeError("safe_concat_file requires paths and job_dir")

    # If a single path was passed, wrap it in a list.
    if isinstance(paths, (str, Path)):
        paths = [paths]

    return write_concat_file(paths=paths, job_dir=job_dir, filename=filename)
