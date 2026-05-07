from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.agents.umbrella import VideoAgentUmbrella
from app.schemas.state import JobStage
from app.schemas.video import Scene, SceneAsset, ScriptPlan, SourceItem, VideoScore
from app.services.checkpointer import JsonCheckpointer
from app.utils import resource_gate
from app.utils.resource_gate import HardwarePreflightError, ResourceBudget, LocalResourceGate


def _sample_script() -> ScriptPlan:
    source = SourceItem(title="Test", url="https://example.com", publisher="Example", why_used="Fixture")
    return ScriptPlan(
        title="Test Video",
        topic="AI",
        hook="A quick hook",
        total_duration_sec=20,
        tone="documentary",
        summary="A test script.",
        sources=[source],
        scenes=[
            Scene(
                scene_id="scene_alpha",
                scene_number=1,
                start_sec=0.0,
                end_sec=10.0,
                narration="Hello world.",
                visual_description="Simple visual",
                on_screen_text="Hello",
                image_prompt="A test image",
            )
        ],
    )


def _sample_assets() -> list[SceneAsset]:
    return [
        SceneAsset(
            scene_id="scene_alpha",
            scene_number=1,
            image_path="scene_1.png",
            audio_path="scene_1.wav",
            alignment_score=5.0,
            quality_score=5.0,
            image_generated_by="test",
            audio_generated_by="test",
        )
    ]


class SlowRepairAgent:
    async def run(self, *args, **kwargs):
        await asyncio.sleep(60)
        return _sample_assets()


class CountingRepairAgent:
    def __init__(self) -> None:
        self.calls = 0

    async def run(self, *args, **kwargs):
        self.calls += 1
        return _sample_assets()


class FakeCompileAgent:
    def __init__(self, output_path: Path) -> None:
        self.output_path = output_path

    async def run(self, *args, **kwargs):
        self.output_path.write_bytes(b"fake video bytes")
        return str(self.output_path)


class ConstantVideoScoreAgent:
    def __init__(self, score: float = 4.0) -> None:
        self.score = score

    async def run(self, *args, **kwargs):
        return VideoScore(score=self.score, strengths=[], weaknesses=["still weak"], weak_scene_numbers=[1])


@pytest.mark.asyncio
async def test_video_repair_attempt_times_out_and_returns_original_assets(tmp_path: Path, monkeypatch):
    """A single hanging repair attempt must not hang the pipeline forever."""
    monkeypatch.setattr("app.config.settings.image_timeout_seconds", 1)
    monkeypatch.setattr("app.config.settings.max_video_repair_retries", 3)

    umbrella = VideoAgentUmbrella()
    umbrella.repair_agent = SlowRepairAgent()
    checkpoint = JsonCheckpointer().create("job_deadbeef01", str(tmp_path / "job_deadbeef01"), {"niche": "test"})
    original_assets = _sample_assets()
    original_video = str(tmp_path / "job_deadbeef01" / "draft.mp4")
    score = VideoScore(score=4.0, strengths=[], weaknesses=["weak"], weak_scene_numbers=[1])

    assets, video_path, new_score = await umbrella._bounded_video_repair(
        _sample_script(), original_assets, original_video, score, tmp_path / "job_deadbeef01", checkpoint
    )

    assert assets == original_assets
    assert video_path == original_video
    assert new_score.score == 4.0
    assert checkpoint.current_stage == JobStage.VIDEO_REPAIR


@pytest.mark.asyncio
async def test_video_repair_timeout_does_not_compile_or_rescore(tmp_path: Path, monkeypatch):
    """After repair timeout, compile/score stages should not run against stale assets."""
    monkeypatch.setattr("app.config.settings.image_timeout_seconds", 1)
    umbrella = VideoAgentUmbrella()
    umbrella.repair_agent = SlowRepairAgent()
    umbrella.video_compile_agent = FakeCompileAgent(tmp_path / "should_not_exist.mp4")
    umbrella.video_score_agent = ConstantVideoScoreAgent(score=2.0)
    checkpoint = JsonCheckpointer().create("job_deadbeef02", str(tmp_path / "job_deadbeef02"), {"niche": "test"})

    await umbrella._bounded_video_repair(
        _sample_script(), _sample_assets(), "draft.mp4", VideoScore(score=4.0, strengths=[], weaknesses=[], weak_scene_numbers=[1]), tmp_path / "job_deadbeef02", checkpoint
    )

    assert not (tmp_path / "should_not_exist.mp4").exists()


@pytest.mark.asyncio
async def test_video_repair_stops_after_no_monotonic_improvement(tmp_path: Path, monkeypatch):
    """Bounded repair should stop after repeated non-improving scores."""
    monkeypatch.setattr("app.config.settings.image_timeout_seconds", 5)
    monkeypatch.setattr("app.config.settings.max_video_repair_retries", 3)
    umbrella = VideoAgentUmbrella()

    def _fake_sync_save_artifact(*args, **kwargs):
        return None

    if hasattr(umbrella.checkpointer, "save_artifact"):
        umbrella.checkpointer.save_artifact = _fake_sync_save_artifact

    if hasattr(umbrella.checkpointer, "save_artifact_manifest"):
        umbrella.checkpointer.save_artifact_manifest = _fake_sync_save_artifact

    repair_agent = CountingRepairAgent()
    umbrella.repair_agent = repair_agent
    umbrella.video_compile_agent = FakeCompileAgent(tmp_path / "job_deadbeef03" / "repaired.mp4")
    umbrella.video_score_agent = ConstantVideoScoreAgent(score=4.0)
    checkpoint = JsonCheckpointer().create("job_deadbeef03", str(tmp_path / "job_deadbeef03"), {"niche": "test"})

    await umbrella._bounded_video_repair(
        _sample_script(), _sample_assets(), "draft.mp4", VideoScore(score=4.0, strengths=[], weaknesses=[], weak_scene_numbers=[1]), tmp_path / "job_deadbeef03", checkpoint
    )

    assert repair_agent.calls == 2
    assert checkpoint.retry_counts["video_repair"] == 2


def test_hardware_preflight_rejects_low_ram(monkeypatch, tmp_path: Path):
    """The job should fail before any work when available RAM is below the configured floor."""
    monkeypatch.setattr("app.config.settings.min_free_ram_gb", 6.0)
    monkeypatch.setattr(
        resource_gate,
        "get_resource_budget",
        lambda output_dir=None: ResourceBudget(free_ram_gb=1.5, free_disk_gb=100.0, cpu_count=4),
    )

    with pytest.raises(HardwarePreflightError, match="Insufficient RAM"):
        resource_gate.run_hardware_preflight(30, tmp_path)


def test_hardware_preflight_rejects_low_disk_before_ollama(monkeypatch, tmp_path: Path):
    """Disk starvation should be rejected immediately without touching Ollama."""
    monkeypatch.setattr("app.config.settings.min_free_ram_gb", 1.0)
    monkeypatch.setattr("app.config.settings.min_free_disk_gb", 5.0)
    monkeypatch.setattr("app.config.settings.disk_gb_per_video_second", 0.05)
    monkeypatch.setattr(
        resource_gate,
        "get_resource_budget",
        lambda output_dir=None: ResourceBudget(free_ram_gb=16.0, free_disk_gb=0.5, cpu_count=4),
    )
    monkeypatch.setattr(resource_gate, "assert_ollama_ready", lambda: (_ for _ in ()).throw(AssertionError("should not call ollama")))

    with pytest.raises(HardwarePreflightError, match="Insufficient disk"):
        resource_gate.run_hardware_preflight(120, tmp_path)
