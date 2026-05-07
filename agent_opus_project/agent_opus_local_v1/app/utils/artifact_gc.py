from __future__ import annotations

import shutil
import time
from pathlib import Path

from app.config import settings


def cleanup_orphaned_temp_files(job_dir: str | Path, *, keep_logs: bool = True) -> None:
    """Remove known temp artifacts from failed/interrupted jobs without deleting audit files."""

    job_dir = Path(job_dir)
    if not job_dir.exists():
        return
    patterns = ["*.tmp", "concat.txt", "*.partial", "*_repair_tmp.*"]
    for pattern in patterns:
        for path in job_dir.rglob(pattern):
            if path.is_file():
                try:
                    path.unlink()
                except Exception:
                    pass
    if not keep_logs:
        shutil.rmtree(job_dir / "logs", ignore_errors=True)


def cleanup_old_jobs(output_dir: str | Path) -> None:
    """Best-effort retention cleaner for completed/failed local job folders."""

    root = Path(output_dir)
    if not root.exists():
        return
    now = time.time()
    for job_dir in root.glob("job_*"):
        if not job_dir.is_dir():
            continue
        checkpoint = job_dir / "checkpoint.json"
        if not checkpoint.exists():
            continue
        age_days = (now - job_dir.stat().st_mtime) / 86400
        text = checkpoint.read_text(encoding="utf-8", errors="ignore")
        failed = '"status": "failed"' in text
        max_age = settings.artifact_retention_failed_days if failed else settings.artifact_retention_completed_days
        if age_days > max_age:
            shutil.rmtree(job_dir, ignore_errors=True)
