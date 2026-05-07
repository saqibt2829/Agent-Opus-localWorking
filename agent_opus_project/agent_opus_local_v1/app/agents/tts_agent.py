from __future__ import annotations

import asyncio
from pathlib import Path

from app.config import settings
from app.schemas.video import SceneAsset, ScriptPlan
from app.services.tts_service import TTSService
from app.services.validators import AudioValidator
from app.utils.resource_gate import global_resource_gate


class TTSAgent:
    def __init__(self) -> None:
        self.tts = TTSService()

    async def run(self, script: ScriptPlan, job_dir: str, language_code: str) -> list[SceneAsset]:
        assets: list[SceneAsset] = []
        for scene in script.scenes:
            audio_path = str(Path(job_dir) / f"scene_{scene.scene_number}.mp3")
            async with global_resource_gate.heavy("tts"):
                audio_path, provenance = await asyncio.wait_for(
                    asyncio.to_thread(self.tts.synthesize, scene.narration, audio_path, language_code),
                    timeout=settings.tts_timeout_seconds,
                )
            report = AudioValidator.validate(audio_path, generated_by=provenance)
            assets.append(
                SceneAsset(
                    scene_id=scene.scene_id,
                    scene_number=scene.scene_number,
                    image_path="",
                    audio_path=audio_path,
                    subtitle=scene.on_screen_text,
                    duration_sec=float(report.metadata.get("duration_seconds") or max(0.0, scene.end_sec - scene.start_sec)),
                    selected_sfx=scene.sfx_hint,
                    audio_generated_by=provenance,
                    blocking_errors=report.blocking_errors,
                    warnings=report.warnings,
                )
            )
        return assets
