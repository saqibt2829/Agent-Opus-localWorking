from __future__ import annotations

from pydantic import ConfigDict

from app.config import settings
from app.schemas.video import ResearchPack, Scene, ScriptPlan, StrictBaseModel
from app.services.llm_router import LLMRouter
from app.utils.timing import chunk_duration_boundaries


class ScriptPlanPayload(StrictBaseModel):
    model_config = ConfigDict(strict=True)
    title: str
    hook: str
    summary: str
    scenes: list[Scene]


class ScriptAgent:
    def __init__(self) -> None:
        self.llm = LLMRouter()

    async def run(self, research: ResearchPack, duration_seconds: int, tone: str) -> ScriptPlan:
        boundaries = chunk_duration_boundaries(duration_seconds, target_chunk=12)
        scene_count = len(boundaries)
        prompt = f"""
You are a scriptwriter for vertical short-form video.
Use only the research provided below.

{research.to_markdown()}

Write a {duration_seconds}-second script in a {tone} tone.
Requirements:
- Create exactly {scene_count} scenes.
- Keep each scene roughly aligned with 10-15 second chunks.
- Make the hook strong in the first scene.
- Keep narration natural and specific.
- Include visually distinct scene descriptions.
- Each scene must have scene_number, start_sec, end_sec, narration, visual_description, on_screen_text, image_prompt.
- Keep claims grounded in the supplied research.

Return strict JSON with title, hook, summary, scenes only.
For scene timing, use these boundaries exactly:
{boundaries}
"""
        try:
            payload = self.llm.generate_json(prompt=prompt, schema=ScriptPlanPayload, gemini_model=settings.script_model)
            if len(payload.scenes) == len(boundaries):
                return ScriptPlan(
                    title=payload.title,
                    topic=research.topic,
                    hook=payload.hook,
                    total_duration_sec=duration_seconds,
                    tone=tone,
                    summary=payload.summary,
                    scenes=payload.scenes,
                    sources=research.sources,
                )
        except Exception:
            pass

        scenes = []
        for i, (start, end) in enumerate(boundaries, start=1):
            angle = research.angles[min(i - 1, len(research.angles) - 1)] if research.angles else "news explainer"
            scenes.append(
                Scene(
                    scene_number=i,
                    start_sec=float(start),
                    end_sec=float(end),
                    narration=f"Scene {i}. {research.topic}. This section explains why the topic matters right now and what viewers should notice.",
                    visual_description=f"Cinematic, relevant visual for {research.topic} scene {i}.",
                    on_screen_text=f"{research.topic} — scene {i}",
                    image_prompt=f"Create a cinematic vertical image for {research.topic}, scene {i}, matching this visual intent: {angle}",
                    sfx_hint="Subtle ambient whoosh",
                )
            )

        return ScriptPlan(
            title=f"{research.topic}: What changed and why it matters",
            topic=research.topic,
            hook=f"Why is {research.topic} suddenly everywhere?",
            total_duration_sec=duration_seconds,
            tone=tone,
            summary=research.summary,
            scenes=scenes,
            sources=research.sources,
        )
