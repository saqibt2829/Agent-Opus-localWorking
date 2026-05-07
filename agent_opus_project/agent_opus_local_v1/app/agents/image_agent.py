from __future__ import annotations

import asyncio
from pathlib import Path

from app.config import settings
from app.schemas.video import ScriptPlan, SceneAsset
from app.services.image_service import ImageService
from app.services.validators import ImageValidator
from app.utils.resource_gate import global_resource_gate


class ImageAgent:
    def __init__(self) -> None:
        self.images = ImageService()

    async def run(self, script: ScriptPlan, assets: list[SceneAsset], job_dir: str) -> list[SceneAsset]:
        by_scene = {a.scene_number: a for a in assets}
        for scene in script.scenes:
            image_path = str(Path(job_dir) / f"scene_{scene.scene_number}.png")
            async with global_resource_gate.heavy("image_generation"):
                image_path, provenance = await asyncio.wait_for(
                    asyncio.to_thread(self.images.generate_image, scene.image_prompt, image_path),
                    timeout=settings.image_timeout_seconds,
                )
            report = ImageValidator.validate(image_path, generated_by=provenance)
            asset = by_scene[scene.scene_number]
            asset.scene_id = scene.scene_id
            asset.image_path = image_path
            asset.image_generated_by = provenance
            asset.alignment_score = self.images.score_alignment(scene.narration, scene.visual_description, image_path)
            asset.quality_score = self.images.score_quality(image_path)
            asset.blocking_errors = list(set(asset.blocking_errors + report.blocking_errors))
            asset.warnings = list(set(asset.warnings + report.warnings))
        return list(by_scene.values())
