from __future__ import annotations

from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr, conint, constr


class JobStage(str, Enum):
    CREATED = "created"
    TOPIC = "topic"
    RESEARCH = "research"
    SCRIPT = "script"
    SCRIPT_SCORE = "script_score"
    TTS = "tts"
    IMAGES = "images"
    IMAGE_REPAIR = "image_repair"
    VIDEO_COMPILE = "video_compile"
    VIDEO_SCORE = "video_score"
    VIDEO_REPAIR = "video_repair"
    COMPLETED = "completed"
    FAILED = "failed"


class ArtifactManifest(BaseModel):
    """Content-addressed media artifact record.

    Checkpoints store this instead of a naked path so resume can detect stale,
    missing, or replaced files.
    """

    model_config = ConfigDict(strict=True)

    path: StrictStr
    sha256: StrictStr
    bytes: StrictInt
    generated_by: StrictStr
    duration_seconds: float | None = None
    media_type: StrictStr = "unknown"
    blocking_errors: List[StrictStr] = Field(default_factory=list)
    warnings: List[StrictStr] = Field(default_factory=list)


class ValidationReport(BaseModel):
    """Two-tier validation result: hard blockers and soft warnings."""

    model_config = ConfigDict(strict=True)

    valid: bool
    blocking_errors: List[StrictStr] = Field(default_factory=list)
    warnings: List[StrictStr] = Field(default_factory=list)
    metadata: Dict[str, Any] = Field(default_factory=dict)


class StageRecord(BaseModel):
    """Audit record for one workflow stage."""

    model_config = ConfigDict(strict=True)

    stage: JobStage
    ok: bool
    started_at: StrictStr = Field(default_factory=lambda: datetime.utcnow().isoformat())
    finished_at: StrictStr = Field(default_factory=lambda: datetime.utcnow().isoformat())
    summary: StrictStr = ""
    error: Optional[StrictStr] = None
    output_keys: List[StrictStr] = Field(default_factory=list)


class JobCheckpoint(BaseModel):
    """Durable strict checkpoint for one long-running video job."""

    model_config = ConfigDict(strict=True)

    checkpoint_schema_version: StrictInt = 2
    app_version: StrictStr = "agent-opus-local-reliability-v2"
    job_id: constr(pattern=r"^job_[a-f0-9]{10}$")
    job_dir: StrictStr
    current_stage: JobStage = JobStage.CREATED
    status: StrictStr = "running"
    created_at: StrictStr = Field(default_factory=lambda: datetime.utcnow().isoformat())
    updated_at: StrictStr = Field(default_factory=lambda: datetime.utcnow().isoformat())
    request: Dict[str, Any] = Field(default_factory=dict)
    data: Dict[str, Any] = Field(default_factory=dict)
    artifacts: Dict[str, ArtifactManifest] = Field(default_factory=dict)
    stage_history: List[StageRecord] = Field(default_factory=list)
    retry_counts: Dict[str, StrictInt] = Field(default_factory=dict)

    def touch(self) -> None:
        self.updated_at = datetime.utcnow().isoformat()

    def mark_stage(
        self,
        stage: JobStage,
        ok: bool,
        summary: str = "",
        error: Optional[str] = None,
        output_keys: Optional[List[str]] = None,
    ) -> None:
        self.current_stage = stage
        self.stage_history.append(
            StageRecord(
                stage=stage,
                ok=ok,
                summary=str(summary),
                error=str(error) if error is not None else None,
                output_keys=[str(item) for item in (output_keys or [])],
            )
        )
        self.touch()

    @property
    def path(self) -> Path:
        return Path(self.job_dir) / "checkpoint.json"
