from __future__ import annotations

import asyncio
import uuid
from pathlib import Path
from typing import Any, Callable, Dict

from app.agents.image_agent import ImageAgent
from app.agents.repair_agent import RepairAgent
from app.agents.research_agent import ResearchAgent
from app.agents.script_agent import ScriptAgent
from app.agents.script_score_agent import ScriptScoreAgent
from app.agents.topic_agent import TopicAgent
from app.agents.tts_agent import TTSAgent
from app.agents.video_compile_agent import VideoCompileAgent
from app.agents.video_score_agent import VideoScoreAgent
from app.config import settings
from app.schemas.api import JobRequest
from app.schemas.state import JobCheckpoint, JobStage, ValidationReport
from app.schemas.video import ResearchPack, SceneAsset, ScriptPlan, ScriptScore, VideoScore
from app.services.checkpointer import JsonCheckpointer
from app.services.validators import AudioValidator, ImageValidator, VideoValidator
from app.utils.artifact_gc import cleanup_orphaned_temp_files
from app.utils.job_locks import acquire_job_lock
from app.utils.logging import get_logger
from app.utils.resource_gate import run_hardware_preflight
from app.utils.security import validate_job_id


class VideoAgentUmbrella:
    """Fault-tolerant top-level Agent Opus workflow orchestrator."""

    def __init__(self) -> None:
        self.logger = get_logger("umbrella")
        self.topic_agent = TopicAgent()
        self.research_agent = ResearchAgent()
        self.script_agent = ScriptAgent()
        self.script_score_agent = ScriptScoreAgent()
        self.tts_agent = TTSAgent()
        self.image_agent = ImageAgent()
        self.video_compile_agent = VideoCompileAgent()
        self.video_score_agent = VideoScoreAgent()
        self.repair_agent = RepairAgent()
        self.checkpointer = JsonCheckpointer()

        self.agent_registry: dict[str, Callable[..., Any]] = {
            "topic": self.topic_agent.run,
            "research": self.research_agent.run,
            "scriptwriter": self.script_agent.run,
            "script_score": self.script_score_agent.run,
            "tts": self.tts_agent.run,
            "images": self.image_agent.run,
            "compile_video": self.video_compile_agent.run,
            "video_score": self.video_score_agent.run,
            "repair": self.repair_agent.run,
        }

    def list_agents(self) -> list[str]:
        return list(self.agent_registry.keys())

    async def _with_timeout(self, label: str, coro, timeout: int | None = None):
        """Bound individual agent calls so external APIs or local tools cannot hang forever."""
        try:
            return await asyncio.wait_for(coro, timeout=timeout or settings.agent_timeout_seconds)
        except asyncio.TimeoutError as exc:
            raise TimeoutError(f"Agent stage `{label}` exceeded timeout") from exc

    async def run_agent(self, agent_name: str, payload: Dict[str, Any]) -> Any:
        if agent_name not in self.agent_registry:
            raise ValueError(f"Unknown agent: {agent_name}")
        return await self.agent_registry[agent_name](**payload)

    async def run_full_pipeline(self, req: JobRequest) -> dict[str, Any]:
        """Run or resume one job with preflight, per-job lock, and DAG-aware resume."""

        out_dir = Path(settings.output_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        run_hardware_preflight(req.duration_seconds, out_dir)

        if req.resume_job_id:
            job_id = validate_job_id(req.resume_job_id)
            job_dir = out_dir / job_id
        else:
            job_id = f"job_{uuid.uuid4().hex[:10]}"
            job_dir = out_dir / job_id
        job_dir.mkdir(parents=True, exist_ok=True)

        with acquire_job_lock(job_dir):
            if req.resume_job_id:
                checkpoint = self.checkpointer.load(job_dir)
                if checkpoint is None:
                    raise ValueError(f"No checkpoint found for resume job_id={job_id}")
                self.logger.info("Resuming job %s from stage %s", job_id, checkpoint.current_stage)
            else:
                checkpoint = self.checkpointer.create(job_id, str(job_dir), req.model_dump(mode="json"))

            try:
                result = await self._execute_pipeline(req, job_id, job_dir, checkpoint)
            except Exception as exc:
                cleanup_orphaned_temp_files(job_dir, keep_logs=True)
                self.checkpointer.fail(checkpoint, checkpoint.current_stage, exc)
                raise

            return result

    async def _execute_pipeline(
        self,
        req: JobRequest,
        job_id: str,
        job_dir: Path,
        checkpoint: JobCheckpoint,
    ) -> dict[str, Any]:
        """Execute ordered DAG nodes, reconstructing prior node outputs from checkpoint."""

        topic = await self._get_or_run_topic(req, checkpoint)
        research = await self._get_or_run_research(topic, checkpoint)
        script, script_score = await self._get_or_run_script_loop(req, research, checkpoint)
        assets = await self._get_or_run_tts(req, script, job_dir, checkpoint)
        assets = await self._get_or_run_images(script, assets, job_dir, checkpoint)
        assets = await self._repair_weak_images(script, assets, job_dir, checkpoint)
        video_path = await self._get_or_run_compile(script, assets, job_dir, checkpoint)
        video_score = await self._get_or_run_video_score(script, assets, video_path, checkpoint)
        assets, video_path, video_score = await self._bounded_video_repair(
            script, assets, video_path, video_score, job_dir, checkpoint
        )

        checkpoint.status = "completed" if video_score.score >= settings.video_score_threshold else "completed_with_warnings"
        checkpoint.mark_stage(JobStage.COMPLETED, ok=True, summary="Pipeline finished")
        self.checkpointer.save(checkpoint)

        result = {
            "status": checkpoint.status,
            "job_id": job_id,
            "selected_topic": topic,
            "script_score": script_score.model_dump(mode="json"),
            "video_score": video_score.model_dump(mode="json"),
            "output_video": video_path,
            "job_dir": str(job_dir),
            "checkpoint": str(checkpoint.path),
            "agents": self.list_agents(),
            "sources": [source.model_dump(mode="json") for source in research.sources],
        }
        self.checkpointer.write_result(job_dir, result)
        return result

    async def _get_or_run_topic(self, req: JobRequest, checkpoint: JobCheckpoint) -> str:
        if "topic" in checkpoint.data:
            return str(checkpoint.data["topic"])
        topic = req.force_topic or (await self._with_timeout("topic", self.topic_agent.run(req.niche))).topic
        self.checkpointer.save_data(checkpoint, JobStage.TOPIC, "topic", topic, "Selected topic")
        return topic

    async def _get_or_run_research(self, topic: str, checkpoint: JobCheckpoint) -> ResearchPack:
        if "research" in checkpoint.data:
            return ResearchPack.model_validate(checkpoint.data["research"])
        research = await self._with_timeout("research", self.research_agent.run(topic))
        self.checkpointer.save_data(checkpoint, JobStage.RESEARCH, "research", research, "Research pack generated")
        return research

    async def _get_or_run_script_loop(
        self, req: JobRequest, research: ResearchPack, checkpoint: JobCheckpoint
    ) -> tuple[ScriptPlan, ScriptScore]:
        if "script" in checkpoint.data and "script_score" in checkpoint.data:
            script = ScriptPlan.model_validate(checkpoint.data["script"])
            score = ScriptScore.model_validate(checkpoint.data["script_score"])
            if score.score >= settings.script_score_threshold:
                return script, score

        last_script: ScriptPlan | None = None
        last_score: ScriptScore | None = None
        for attempt in range(1, min(settings.max_script_retries, 3) + 1):
            checkpoint.retry_counts["script"] = attempt
            script = await self._with_timeout("script", self.script_agent.run(research, req.duration_seconds, req.tone))
            self.checkpointer.save_data(checkpoint, JobStage.SCRIPT, "script", script, f"Script generated attempt {attempt}")
            score = await self._with_timeout("script_score", self.script_score_agent.run(script))
            self.checkpointer.save_data(checkpoint, JobStage.SCRIPT_SCORE, "script_score", score, f"Script scored {score.score:.2f}")
            last_script, last_score = script, score
            if score.score >= settings.script_score_threshold:
                return script, score

        checkpoint.status = "failed"
        reason = "Script never reached score threshold after bounded retries."
        checkpoint.mark_stage(JobStage.FAILED, ok=False, summary=reason)
        self.checkpointer.save(checkpoint)
        raise RuntimeError(reason + f" Last score={last_score.score if last_score else 'none'}")

    async def _get_or_run_tts(self, req: JobRequest, script: ScriptPlan, job_dir: Path, checkpoint: JobCheckpoint) -> list[SceneAsset]:
        if "assets_after_tts" in checkpoint.data:
            return [SceneAsset.model_validate(item) for item in checkpoint.data["assets_after_tts"]]
        assets = await self._with_timeout("tts", self.tts_agent.run(script, str(job_dir), req.language_code), settings.tts_timeout_seconds * max(1, len(script.scenes)))
        self._persist_scene_artifacts(checkpoint, JobStage.TTS, assets, include_audio=True, include_image=False)
        self.checkpointer.save_data(checkpoint, JobStage.TTS, "assets_after_tts", assets, "Voiceover generated and validated")
        return assets

    async def _get_or_run_images(self, script: ScriptPlan, assets: list[SceneAsset], job_dir: Path, checkpoint: JobCheckpoint) -> list[SceneAsset]:
        if "assets_after_images" in checkpoint.data:
            return [SceneAsset.model_validate(item) for item in checkpoint.data["assets_after_images"]]
        assets = await self._with_timeout("images", self.image_agent.run(script, assets, str(job_dir)), settings.image_timeout_seconds * max(1, len(script.scenes)))
        self._persist_scene_artifacts(checkpoint, JobStage.IMAGES, assets, include_audio=False, include_image=True)
        self.checkpointer.save_data(checkpoint, JobStage.IMAGES, "assets_after_images", assets, "Scene images generated and validated")
        return assets

    async def _repair_weak_images(self, script: ScriptPlan, assets: list[SceneAsset], job_dir: Path, checkpoint: JobCheckpoint) -> list[SceneAsset]:
        if "assets_after_image_repair" in checkpoint.data:
            return [SceneAsset.model_validate(item) for item in checkpoint.data["assets_after_image_repair"]]
        weak_image_scenes = [a.scene_number for a in assets if a.alignment_score < 7.0 or a.quality_score < 7.0]
        if not weak_image_scenes:
            return assets
        before = self._average_asset_score(assets)
        repaired = await self._with_timeout("image_repair", self.repair_agent.run(script, assets, weak_image_scenes, str(job_dir)), settings.image_timeout_seconds * max(1, len(weak_image_scenes)))
        after = self._average_asset_score(repaired)
        if after <= before:
            self.logger.warning("Image repair did not improve average score %.2f -> %.2f", before, after)
            return assets
        self._persist_scene_artifacts(checkpoint, JobStage.IMAGE_REPAIR, repaired, include_audio=False, include_image=True)
        self.checkpointer.save_data(
            checkpoint,
            JobStage.IMAGE_REPAIR,
            "assets_after_image_repair",
            repaired,
            f"Repaired weak image scenes: {weak_image_scenes}",
        )
        return repaired

    async def _get_or_run_compile(self, script: ScriptPlan, assets: list[SceneAsset], job_dir: Path, checkpoint: JobCheckpoint) -> str:
        manifest = checkpoint.artifacts.get("output_video")
        if manifest:
            report = VideoValidator.validate(manifest.path, generated_by=manifest.generated_by)
            if report.valid:
                return manifest.path
        video_path = await self._with_timeout("video_compile", self.video_compile_agent.run(script, assets, str(job_dir)), settings.ffmpeg_timeout_seconds * max(1, len(assets)))
        report = VideoValidator.validate(video_path, generated_by="ffmpeg")
        self.checkpointer.save_artifact(
            checkpoint,
            JobStage.VIDEO_COMPILE,
            "output_video",
            video_path,
            "Compiled draft video",
            generated_by="ffmpeg",
            media_type="video",
            validation=report,
        )
        return video_path

    async def _get_or_run_video_score(
        self, script: ScriptPlan, assets: list[SceneAsset], video_path: str, checkpoint: JobCheckpoint
    ) -> VideoScore:
        if "video_score" in checkpoint.data:
            return VideoScore.model_validate(checkpoint.data["video_score"])
        video_score = await self._with_timeout("video_score", self.video_score_agent.run(script, assets, video_path))
        self.checkpointer.save_data(checkpoint, JobStage.VIDEO_SCORE, "video_score", video_score, f"Video scored {video_score.score:.2f}")
        return video_score

    async def _bounded_video_repair(
        self,
        script: ScriptPlan,
        assets: list[SceneAsset],
        video_path: str,
        video_score: VideoScore,
        job_dir: Path,
        checkpoint: JobCheckpoint,
    ) -> tuple[list[SceneAsset], str, VideoScore]:
        previous_score = video_score.score
        no_improvement = 0
        max_attempts = min(settings.max_video_repair_retries, 3)
        for attempt in range(1, max_attempts + 1):
            if video_score.score >= settings.video_score_threshold:
                break
            if not video_score.weak_scene_numbers:
                break
            checkpoint.retry_counts["video_repair"] = attempt
            try:
                # Each repair attempt gets its own hard timeout. Do not multiply by
                # weak scene count: a single stuck image/repair call must not hold
                # the whole pipeline hostage.
                assets = await asyncio.wait_for(
                    self.repair_agent.run(script, assets, video_score.weak_scene_numbers, str(job_dir)),
                    timeout=settings.image_timeout_seconds,
                )
            except asyncio.TimeoutError:
                self.logger.warning(
                    "Stopping video repair: attempt %s exceeded %s seconds",
                    attempt,
                    settings.image_timeout_seconds,
                )
                checkpoint.mark_stage(
                    JobStage.VIDEO_REPAIR,
                    ok=False,
                    summary=f"Video repair attempt {attempt} timed out",
                    error=f"Repair attempt exceeded {settings.image_timeout_seconds} seconds",
                )
                self.checkpointer.save(checkpoint)
                break
            self.checkpointer.save_data(checkpoint, JobStage.VIDEO_REPAIR, f"assets_after_video_repair_{attempt}", assets, f"Repair attempt {attempt}")
            video_path = await self._with_timeout("video_compile", self.video_compile_agent.run(script, assets, str(job_dir)), settings.ffmpeg_timeout_seconds * max(1, len(assets)))
            report = VideoValidator.validate(video_path, generated_by="ffmpeg")
            self.checkpointer.save_artifact(
                checkpoint,
                JobStage.VIDEO_COMPILE,
                f"output_video_repair_{attempt}",
                video_path,
                f"Recompiled video after repair attempt {attempt}",
                generated_by="ffmpeg",
                media_type="video",
                validation=report,
            )
            video_score = await self._with_timeout("video_score", self.video_score_agent.run(script, assets, video_path))
            self.checkpointer.save_data(checkpoint, JobStage.VIDEO_SCORE, f"video_score_repair_{attempt}", video_score, f"Repair video score {video_score.score:.2f}")
            if video_score.score <= previous_score + 0.2:
                no_improvement += 1
            else:
                no_improvement = 0
            previous_score = video_score.score
            if no_improvement >= 2:
                self.logger.warning("Stopping repair: no monotonic improvement after %s attempts", attempt)
                break
        return assets, video_path, video_score

    def _persist_scene_artifacts(
        self,
        checkpoint: JobCheckpoint,
        stage: JobStage,
        assets: list[SceneAsset],
        *,
        include_audio: bool,
        include_image: bool,
    ) -> None:
        for asset in assets:
            if include_audio and asset.audio_path:
                report = AudioValidator.validate(asset.audio_path, generated_by=asset.audio_generated_by)
                self.checkpointer.save_artifact(
                    checkpoint,
                    stage,
                    f"scene_{asset.scene_number}_audio",
                    asset.audio_path,
                    f"Scene {asset.scene_number} audio artifact",
                    generated_by=asset.audio_generated_by,
                    media_type="audio",
                    validation=report,
                )
            if include_image and asset.image_path:
                report = ImageValidator.validate(asset.image_path, generated_by=asset.image_generated_by)
                self.checkpointer.save_artifact(
                    checkpoint,
                    stage,
                    f"scene_{asset.scene_number}_image",
                    asset.image_path,
                    f"Scene {asset.scene_number} image artifact",
                    generated_by=asset.image_generated_by,
                    media_type="image",
                    validation=report,
                )

    @staticmethod
    def _average_asset_score(assets: list[SceneAsset]) -> float:
        if not assets:
            return 0.0
        return sum((a.alignment_score + a.quality_score) / 2 for a in assets) / len(assets)
