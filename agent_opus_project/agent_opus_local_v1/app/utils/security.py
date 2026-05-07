from __future__ import annotations

import html
import re
from pathlib import Path
from typing import Any

JOB_ID_RE = re.compile(r"^job_[a-f0-9]{10}$")
SECRET_KEY_RE = re.compile(r"(api[_-]?key|token|secret|credential|password)", re.IGNORECASE)


class SecurityError(ValueError):
    """Raised when a requested path or identifier is unsafe."""


def validate_job_id(job_id: str) -> str:
    """Allow only system-generated job ids to prevent path traversal."""

    if not JOB_ID_RE.fullmatch(job_id or ""):
        raise SecurityError(f"Invalid job_id format: {job_id!r}")
    return job_id


def ensure_inside_root(path: str | Path, root: str | Path) -> Path:
    """Resolve a path and guarantee it stays under root."""

    resolved = Path(path).resolve()
    root_resolved = Path(root).resolve()
    try:
        resolved.relative_to(root_resolved)
    except ValueError as exc:
        raise SecurityError(f"Path escapes root: {resolved}") from exc
    return resolved


def escape_ssml_text(text: str) -> str:
    """Escape narration before wrapping it in SSML tags."""

    return html.escape(text or "", quote=False)


def redact_secrets(value: Any) -> Any:
    """Recursively redact secrets before logging/checkpointing."""

    if isinstance(value, dict):
        redacted = {}
        for key, item in value.items():
            redacted[key] = "***REDACTED***" if SECRET_KEY_RE.search(str(key)) else redact_secrets(item)
        return redacted
    if isinstance(value, list):
        return [redact_secrets(item) for item in value]
    if isinstance(value, tuple):
        return tuple(redact_secrets(item) for item in value)
    return value
