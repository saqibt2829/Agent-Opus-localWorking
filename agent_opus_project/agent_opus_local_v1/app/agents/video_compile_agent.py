from pathlib import Path

from app.schemas.video import ScriptPlan, SceneAsset
from app.services.validators import AudioValidator, ImageValidator, VideoValidator
from app.services.video_compiler import VideoCompiler


class VideoCompileAgent:
    def __init__(self) -> None:
        self.compiler = VideoCompiler()

    async def run(self, script: ScriptPlan, assets: list[SceneAsset], job_dir: str) -> str:
        blocking: list[str] = []
        clip_paths: list[str] = []
        by_scene = {scene.scene_number: scene for scene in script.scenes}
        for asset in assets:
            image_report = ImageValidator.validate(asset.image_path, generated_by=asset.image_generated_by)
            audio_report = AudioValidator.validate(asset.audio_path, generated_by=asset.audio_generated_by)
            asset.blocking_errors = list(set(asset.blocking_errors + image_report.blocking_errors + audio_report.blocking_errors))
            asset.warnings = list(set(asset.warnings + image_report.warnings + audio_report.warnings))
            if asset.blocking_errors:
                blocking.extend([f"Scene {asset.scene_number}: {err}" for err in asset.blocking_errors])
        if blocking:
            raise ValueError("Cannot compile video with invalid assets: " + "; ".join(blocking))

        for asset in assets:
            clip_path = str(Path(job_dir) / f"clip_{asset.scene_number}.mp4")
            self.compiler.image_audio_to_clip(asset.image_path, asset.audio_path, clip_path, job_dir=job_dir)
            clip_paths.append(clip_path)

        output_path = str(Path(job_dir) / "final_video.mp4")
        final = self.compiler.concat_clips(clip_paths, output_path, job_dir=job_dir)
        video_report = VideoValidator.validate(final, generated_by="ffmpeg")
        if video_report.blocking_errors:
            raise ValueError("Compiled video failed validation: " + "; ".join(video_report.blocking_errors))
        return final
