from __future__ import annotations

from app.config import settings
from app.schemas.video import SceneAsset, ScriptPlan, VideoScore
from app.services.llm_router import LLMRouter
from app.services.validators import VideoValidator


class VideoScoreAgent:
    def __init__(self) -> None:
        self.llm = LLMRouter()

    async def run(self, script: ScriptPlan, assets: list[SceneAsset], video_path: str) -> VideoScore:
        weak_scenes = [asset.scene_number for asset in assets if asset.alignment_score < 7.0 or asset.quality_score < 7.0 or asset.blocking_errors]
        weak_ids = [asset.scene_id for asset in assets if asset.scene_number in weak_scenes]
        video_report = VideoValidator.validate(video_path, generated_by="ffmpeg")
        if video_report.blocking_errors:
            weak_scenes = [asset.scene_number for asset in assets]
            weak_ids = [asset.scene_id for asset in assets]

        if settings.use_model_based_scoring:
            asset_summary = "\n".join(
                f"Scene {a.scene_number} ({a.scene_id}): alignment={a.alignment_score:.1f}, quality={a.quality_score:.1f}, errors={a.blocking_errors}, warnings={a.warnings}"
                for a in assets
            )
            prompt = f"""
Evaluate this generated short-form video project conservatively.
Return JSON with score, strengths, weaknesses, weak_scene_numbers, weak_scene_ids.

Script:
{script.to_markdown()}

Scene asset metrics:
{asset_summary}

Video validation:
{video_report.model_dump(mode='json')}

Final video path:
{video_path}
"""
            try:
                result = self.llm.generate_json(prompt=prompt, schema=VideoScore, gemini_model=settings.video_score_model)
                if not result.weak_scene_numbers:
                    result.weak_scene_numbers = weak_scenes
                if not result.weak_scene_ids:
                    result.weak_scene_ids = weak_ids
                return result
            except Exception:
                pass

        penalty = 0.4 * len(weak_scenes) + 1.0 * len(video_report.blocking_errors)
        return VideoScore(
            score=max(1.0, round(7.8 - penalty, 2)),
            strengths=["Video file was produced and inspected."] if not video_report.blocking_errors else [],
            weaknesses=(video_report.blocking_errors or []) + (["Some scenes may feel generic or weakly aligned."] if weak_scenes else []),
            weak_scene_numbers=weak_scenes,
            weak_scene_ids=weak_ids,
        )
