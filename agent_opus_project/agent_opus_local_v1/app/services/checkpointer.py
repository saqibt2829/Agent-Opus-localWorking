from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any, Optional

from app.schemas.state import JobStage
from app.schemas.state import ArtifactManifest, JobCheckpoint, JobStage, ValidationReport
from app.utils.security import ensure_inside_root, redact_secrets, validate_job_id



def _normalize_checkpoint_enums(raw: dict) -> dict:
    """Convert JSON string enum values back into JobStage before strict Pydantic validation."""
    if not isinstance(raw, dict):
        return raw

    current_stage = raw.get("current_stage")
    if isinstance(current_stage, str):
        try:
            raw["current_stage"] = JobStage(current_stage)
        except Exception:
            pass

    stage_history = raw.get("stage_history", [])
    if isinstance(stage_history, list):
        for item in stage_history:
            if isinstance(item, dict) and isinstance(item.get("stage"), str):
                try:
                    item["stage"] = JobStage(item["stage"])
                except Exception:
                    pass

    return raw


class CheckpointCorruptionError(RuntimeError):
    """Raised when checkpoint loading fails and no previous checkpoint is usable."""


class JsonCheckpointer:
    """Atomic local checkpointer with artifact manifests and strict validation."""

    filename = "checkpoint.json"
    backup_filename = "checkpoint.prev.json"

    def create(self, job_id: str, job_dir: str, request: dict[str, Any]) -> JobCheckpoint:
        validate_job_id(job_id)
        checkpoint = JobCheckpoint(
            job_id=job_id,
            job_dir=str(Path(job_dir)),
            request=redact_secrets(request),
        )
        self.save(checkpoint)
        return checkpoint

    def load(self, job_dir: str | Path) -> Optional[JobCheckpoint]:
        job_dir = Path(job_dir)
        path = job_dir / self.filename
        if not path.exists():
            return None
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            raw = self._migrate(raw)
            return JobCheckpoint.model_validate(_normalize_checkpoint_enums(raw))
        except Exception as primary_error:
            backup = job_dir / self.backup_filename
            if backup.exists():
                try:
                    raw = json.loads(backup.read_text(encoding="utf-8"))
                    raw = self._migrate(raw)
                    return JobCheckpoint.model_validate(_normalize_checkpoint_enums(raw))
                except Exception as backup_error:
                    raise CheckpointCorruptionError(
                        f"Checkpoint and backup are unreadable: {primary_error}; backup: {backup_error}"
                    ) from backup_error
            raise CheckpointCorruptionError(f"Checkpoint is unreadable: {primary_error}") from primary_error

    def save(self, checkpoint: JobCheckpoint) -> None:
        """Persist checkpoint with atomic writes and a short retry around IO failures."""

        checkpoint.touch()
        path = checkpoint.path
        path.parent.mkdir(parents=True, exist_ok=True)
        content = checkpoint.model_dump_json(indent=2)
        last_error: Exception | None = None
        for _attempt in range(1, 3):
            try:
                if path.exists():
                    self._atomic_write(path.parent / self.backup_filename, path.read_text(encoding="utf-8"))
                self._atomic_write(path, content)
                return
            except OSError as exc:
                last_error = exc
        raise OSError(f"Checkpoint save failed after retries: {last_error}")

    def write_result(self, job_dir: str | Path, result: dict[str, Any]) -> None:
        path = Path(job_dir) / "result.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        self._atomic_write(path, json.dumps(redact_secrets(result), indent=2))

    def save_data(
        self,
        checkpoint: JobCheckpoint,
        stage: JobStage,
        key: str,
        value: Any,
        summary: str,
    ) -> JobCheckpoint:
        checkpoint.data[key] = redact_secrets(self._json_safe(value))
        checkpoint.mark_stage(stage, ok=True, summary=summary, output_keys=[key])
        self.save(checkpoint)
        return checkpoint

    def save_artifact(
        self,
        checkpoint: JobCheckpoint,
        stage: JobStage,
        artifact_name: str,
        artifact_path: str,
        summary: str,
        *,
        generated_by: str = "unknown",
        media_type: str = "unknown",
        validation: ValidationReport | None = None,
        duration_seconds: float | None = None,
    ) -> JobCheckpoint:
        manifest = self.build_artifact_manifest(
            checkpoint,
            artifact_path,
            generated_by=generated_by,
            media_type=media_type,
            validation=validation,
            duration_seconds=duration_seconds,
        )
        if manifest.blocking_errors:
            self._quarantine_artifact(checkpoint, artifact_path, artifact_name)
            raise ValueError(f"Artifact {artifact_name} failed validation: {manifest.blocking_errors}")
        checkpoint.artifacts[artifact_name] = manifest
        checkpoint.mark_stage(stage, ok=True, summary=summary, output_keys=[artifact_name])
        self.save(checkpoint)
        return checkpoint

    def build_artifact_manifest(
        self,
        checkpoint: JobCheckpoint,
        artifact_path: str | Path,
        *,
        generated_by: str,
        media_type: str,
        validation: ValidationReport | None = None,
        duration_seconds: float | None = None,
    ) -> ArtifactManifest:
        path = ensure_inside_root(artifact_path, checkpoint.job_dir)
        if not path.exists():
            raise FileNotFoundError(f"Artifact missing: {path}")
        blocking_errors: list[str] = []
        warnings: list[str] = []
        if validation is not None:
            blocking_errors = list(validation.blocking_errors)
            warnings = list(validation.warnings)
            if duration_seconds is None:
                maybe_duration = validation.metadata.get("duration_seconds")
                if isinstance(maybe_duration, (int, float)):
                    duration_seconds = float(maybe_duration)
        return ArtifactManifest(
            path=str(path),
            sha256=self.sha256_file(path),
            bytes=path.stat().st_size,
            duration_seconds=duration_seconds,
            generated_by=str(generated_by),
            media_type=str(media_type),
            blocking_errors=blocking_errors,
            warnings=warnings,
        )

    def fail(self, checkpoint: JobCheckpoint, stage: JobStage, error: Exception | str) -> JobCheckpoint:
        checkpoint.status = "failed"
        checkpoint.mark_stage(stage, ok=False, summary="Stage failed", error=str(error))
        self.save(checkpoint)
        return checkpoint

    def _quarantine_artifact(self, checkpoint: JobCheckpoint, artifact_path: str | Path, artifact_name: str) -> None:
        """Move invalid artifacts out of publishable paths before failing."""

        try:
            src = ensure_inside_root(artifact_path, checkpoint.job_dir)
            if not src.exists():
                return
            quarantine_dir = Path(checkpoint.job_dir) / "rejected_artifacts"
            quarantine_dir.mkdir(parents=True, exist_ok=True)
            dst = quarantine_dir / f"{artifact_name}_{src.name}"
            os.replace(src, dst)
        except Exception:
            return

    @staticmethod
    def sha256_file(path: str | Path, chunk_size: int = 1024 * 1024) -> str:
        digest = hashlib.sha256()
        with open(path, "rb") as handle:
            for chunk in iter(lambda: handle.read(chunk_size), b""):
                digest.update(chunk)
        return digest.hexdigest()

    @staticmethod
    def _atomic_write(path: str | Path, content: str) -> None:
        path = Path(path)
        tmp = path.with_suffix(path.suffix + ".tmp")
        with open(tmp, "w", encoding="utf-8") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)

    def _json_safe(self, value: Any) -> Any:
        if hasattr(value, "model_dump"):
            return value.model_dump(mode="json")
        if isinstance(value, list):
            return [self._json_safe(item) for item in value]
        if isinstance(value, tuple):
            return [self._json_safe(item) for item in value]
        try:
            json.dumps(value)
            return value
        except TypeError:
            return str(value)

    def _migrate(self, raw: dict[str, Any]) -> dict[str, Any]:
        if "checkpoint_schema_version" not in raw:
            raw["checkpoint_schema_version"] = 2
            raw["app_version"] = "migrated-from-v1"
            job_dir = raw.get("job_dir", "")
            converted = {}
            for name, artifact_path in (raw.get("artifacts") or {}).items():
                try:
                    path = ensure_inside_root(artifact_path, job_dir)
                    if path.exists():
                        converted[name] = {
                            "path": str(path),
                            "sha256": self.sha256_file(path),
                            "bytes": path.stat().st_size,
                            "duration_seconds": None,
                            "generated_by": "migrated_unknown",
                            "media_type": "unknown",
                            "blocking_errors": [],
                            "warnings": ["Migrated from v1 path-only artifact."],
                        }
                except Exception:
                    continue
            raw["artifacts"] = converted
        return raw
