from __future__ import annotations

from typing import List, Optional
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr, confloat, conint


class StrictBaseModel(BaseModel):
    model_config = ConfigDict(strict=True)


class SourceItem(StrictBaseModel):
    title: StrictStr
    url: StrictStr
    publisher: StrictStr
    why_used: StrictStr


class TopicCandidate(StrictBaseModel):
    topic: StrictStr
    score: confloat(ge=0.0, le=10.0)
    rationale: StrictStr


class ResearchPack(StrictBaseModel):
    topic: StrictStr
    summary: StrictStr
    facts: List[StrictStr]
    risks: List[StrictStr] = Field(default_factory=list)
    angles: List[StrictStr] = Field(default_factory=list)
    sources: List[SourceItem]

    def to_markdown(self) -> str:
        facts = "\n".join(f"- {fact}" for fact in self.facts)
        risks = "\n".join(f"- {risk}" for risk in self.risks) or "- None"
        angles = "\n".join(f"- {angle}" for angle in self.angles) or "- None"
        sources = "\n".join(
            f"- {source.title} | {source.publisher} | {source.url} | {source.why_used}"
            for source in self.sources
        )
        return (
            f"# Topic\n{self.topic}\n\n"
            f"# Summary\n{self.summary}\n\n"
            f"# Facts\n{facts}\n\n"
            f"# Risks\n{risks}\n\n"
            f"# Angles\n{angles}\n\n"
            f"# Sources\n{sources}"
        )


class Scene(StrictBaseModel):
    scene_id: StrictStr = Field(default_factory=lambda: f"scene_{uuid4().hex[:12]}")
    scene_number: StrictInt
    start_sec: float
    end_sec: float
    narration: StrictStr
    visual_description: StrictStr
    on_screen_text: StrictStr
    image_prompt: StrictStr
    sfx_hint: Optional[StrictStr] = None


class ScriptPlan(StrictBaseModel):
    title: StrictStr
    topic: StrictStr
    hook: StrictStr
    total_duration_sec: StrictInt
    tone: StrictStr
    summary: StrictStr
    scenes: List[Scene]
    sources: List[SourceItem]

    def to_markdown(self) -> str:
        scenes_md = []
        for scene in self.scenes:
            scenes_md.append(
                f"## Scene {scene.scene_number} [{scene.scene_id}] ({scene.start_sec:.1f}-{scene.end_sec:.1f}s)\n"
                f"Narration: {scene.narration}\n"
                f"Visual: {scene.visual_description}\n"
                f"On-screen text: {scene.on_screen_text}\n"
                f"Image prompt: {scene.image_prompt}\n"
                f"SFX: {scene.sfx_hint or 'None'}"
            )
        sources_md = "\n".join(
            f"- {source.title} | {source.publisher} | {source.url}" for source in self.sources
        )
        return (
            f"# Title\n{self.title}\n\n"
            f"# Topic\n{self.topic}\n\n"
            f"# Hook\n{self.hook}\n\n"
            f"# Tone\n{self.tone}\n\n"
            f"# Summary\n{self.summary}\n\n"
            f"# Scenes\n" + "\n\n".join(scenes_md) + f"\n\n# Sources\n{sources_md}"
        )


class ScriptScore(StrictBaseModel):
    score: confloat(ge=0.0, le=10.0)
    strengths: List[StrictStr]
    weaknesses: List[StrictStr]
    must_fix: List[StrictStr] = Field(default_factory=list)


class SceneAsset(StrictBaseModel):
    scene_id: StrictStr = ""
    scene_number: StrictInt
    image_path: StrictStr
    audio_path: StrictStr = ""
    subtitle: StrictStr = ""
    alignment_score: confloat(ge=0.0, le=10.0) = 0.0
    quality_score: confloat(ge=0.0, le=10.0) = 0.0
    duration_sec: float = 0.0
    selected_sfx: Optional[StrictStr] = None
    image_generated_by: StrictStr = "unknown"
    audio_generated_by: StrictStr = "unknown"
    blocking_errors: List[StrictStr] = Field(default_factory=list)
    warnings: List[StrictStr] = Field(default_factory=list)


class VideoScore(StrictBaseModel):
    score: confloat(ge=0.0, le=10.0)
    strengths: List[StrictStr]
    weaknesses: List[StrictStr]
    weak_scene_numbers: List[StrictInt] = Field(default_factory=list)
    weak_scene_ids: List[StrictStr] = Field(default_factory=list)
