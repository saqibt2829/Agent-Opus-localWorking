from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field, StrictStr, confloat

from app.config import settings
from app.utils.resource_gate import global_resource_gate


class TranscriptSegment(BaseModel):
    model_config = ConfigDict(strict=True)
    start_sec: float
    end_sec: float
    text: StrictStr


class SceneCut(BaseModel):
    model_config = ConfigDict(strict=True)
    scene_number: int
    start_sec: float
    end_sec: float
    confidence: float = 0.0


class HookCandidate(BaseModel):
    model_config = ConfigDict(strict=True)
    start_sec: float
    end_sec: float
    hook_text: StrictStr
    reason: StrictStr
    score: confloat(ge=0.0, le=10.0)


class MediaAnalysisResult(BaseModel):
    """Typed media result; never silently returns [] on failure."""

    model_config = ConfigDict(strict=True)
    ok: bool
    degraded: bool = False
    error: Optional[StrictStr] = None
    transcript: List[TranscriptSegment] = Field(default_factory=list)
    scenes: List[SceneCut] = Field(default_factory=list)


@lru_cache(maxsize=2)
def _load_whisper_model(model_name: str):
    import whisper

    return whisper.load_model(model_name)


class MediaIntelligenceService:
    """Vision/audio bridge with typed errors, lazy Whisper, and resource gating."""

    def transcribe_with_whisper(self, media_path: str, model_name: str | None = None) -> MediaAnalysisResult:
        path = Path(media_path)
        if not path.exists():
            return MediaAnalysisResult(ok=False, error=f"Media file not found: {media_path}")
        model_name = model_name or settings.whisper_model
        try:
            def _run():
                model = _load_whisper_model(model_name)
                return model.transcribe(str(path), verbose=False)

            result = global_resource_gate.run_heavy_sync("whisper", _run)
            segments = [
                TranscriptSegment(
                    start_sec=float(seg.get("start", 0.0)),
                    end_sec=float(seg.get("end", 0.0)),
                    text=str(seg.get("text", "")).strip(),
                )
                for seg in result.get("segments", [])
            ]
            return MediaAnalysisResult(ok=True, transcript=segments, degraded=not bool(segments))
        except Exception as exc:
            return MediaAnalysisResult(ok=False, error=f"Whisper failed: {exc}")

    def detect_scenes(self, video_path: str) -> MediaAnalysisResult:
        path = Path(video_path)
        if not path.exists():
            return MediaAnalysisResult(ok=False, error=f"Video file not found: {video_path}")
        try:
            from scenedetect import ContentDetector, detect

            def _run_scene_detect():
                return detect(str(path), ContentDetector())

            scene_list = global_resource_gate.run_heavy_sync("scene_detection", _run_scene_detect)
            cuts: list[SceneCut] = []
            for i, (start, end) in enumerate(scene_list, start=1):
                cuts.append(
                    SceneCut(
                        scene_number=i,
                        start_sec=float(start.get_seconds()),
                        end_sec=float(end.get_seconds()),
                        confidence=7.0,
                    )
                )
            return MediaAnalysisResult(ok=True, scenes=cuts, degraded=not bool(cuts))
        except Exception as exc:
            return MediaAnalysisResult(ok=False, error=f"Scene detection failed: {exc}")

    def rank_hook_candidates(
        self,
        transcript: List[TranscriptSegment],
        scenes: Optional[List[SceneCut]] = None,
    ) -> List[HookCandidate]:
        candidates: list[HookCandidate] = []
        trigger_words = {"why", "secret", "shocking", "mistake", "truth", "never", "biggest"}
        for segment in transcript:
            words = set(segment.text.lower().split())
            overlap = len(words & trigger_words)
            length_bonus = 1.0 if 4.0 <= segment.end_sec - segment.start_sec <= 18.0 else 0.0
            score = min(10.0, 5.0 + overlap * 1.2 + length_bonus)
            if score >= 6.0:
                candidates.append(
                    HookCandidate(
                        start_sec=segment.start_sec,
                        end_sec=segment.end_sec,
                        hook_text=segment.text,
                        reason="Contains hook-like language and workable short-form duration.",
                        score=score,
                    )
                )
        return sorted(candidates, key=lambda item: item.score, reverse=True)
