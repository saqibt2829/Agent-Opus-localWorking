from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.schemas.state import JobStage
from app.services.checkpointer import JsonCheckpointer
from app.services.local_llm import FakeLLMProvider
from app.schemas.video import ScriptScore
from app.utils.job_locks import JobAlreadyRunningError, acquire_job_lock
from app.utils.security import SecurityError, validate_job_id


def test_job_id_blocks_path_traversal():
    assert validate_job_id("job_abcdef1234") == "job_abcdef1234"
    with pytest.raises(SecurityError):
        validate_job_id("../../evil")


def test_file_lock_rejects_concurrent_resume(tmp_path: Path):
    job_dir = tmp_path / "job_abcdef1234"
    with acquire_job_lock(job_dir):
        with pytest.raises(JobAlreadyRunningError):
            with acquire_job_lock(job_dir):
                pass


def test_checkpointer_uses_backup_when_primary_corrupt(tmp_path: Path):
    cp = JsonCheckpointer()
    job_dir = tmp_path / "job_abcdef1234"
    checkpoint = cp.create("job_abcdef1234", str(job_dir), {"niche": "test"})
    cp.save_data(checkpoint, JobStage.TOPIC, "topic", "safe topic", "topic saved")
    checkpoint.data["topic"] = "backup topic"
    cp.save(checkpoint)
    (job_dir / "checkpoint.json").write_text("{bad json", encoding="utf-8")
    loaded = cp.load(job_dir)
    assert loaded is not None
    assert loaded.job_id == "job_abcdef1234"


def test_fake_llm_provider_returns_strict_fixture():
    provider = FakeLLMProvider(
        {
            "ScriptScore": {
                "score": 8.2,
                "strengths": ["clear hook"],
                "weaknesses": [],
                "must_fix": [],
            }
        }
    )
    result = provider.generate_json("score this", ScriptScore)
    assert result.score == 8.2

from unittest.mock import Mock, patch

from app.utils.resource_gate import HardwarePreflightError, assert_ollama_ready


def test_ollama_preflight_rejects_missing_model(monkeypatch):
    class FakeClient:
        def __init__(self, host: str):
            self.host = host
        def list(self):
            return {"models": [{"name": "other-model:latest"}]}

    fake_ollama = Mock(Client=FakeClient)
    with patch.dict("sys.modules", {"ollama": fake_ollama}):
        with pytest.raises(HardwarePreflightError):
            assert_ollama_ready()
