from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path

from filelock import FileLock, Timeout


class JobAlreadyRunningError(RuntimeError):
    """Raised when a resume request collides with an active job lock."""


@contextmanager
def acquire_job_lock(job_dir: str | Path):
    """Acquire a non-blocking per-job lock; callers should map conflict to HTTP 409."""

    job_dir = Path(job_dir)
    job_dir.mkdir(parents=True, exist_ok=True)
    lock = FileLock(str(job_dir / ".job.lock"))
    try:
        lock.acquire(timeout=0)
    except Timeout as exc:
        raise JobAlreadyRunningError(f"Job is already running: {job_dir.name}") from exc
    try:
        yield
    finally:
        try:
            lock.release()
        except Exception:
            pass
