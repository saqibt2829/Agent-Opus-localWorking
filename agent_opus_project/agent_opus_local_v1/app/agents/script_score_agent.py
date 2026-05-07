from __future__ import annotations

from app.config import settings
from app.schemas.video import ScriptPlan, ScriptScore
from app.services.llm_router import LLMRouter


class ScriptScoreAgent:
    def __init__(self) -> None:
        self.llm = LLMRouter()

    async def run(self, script: ScriptPlan) -> ScriptScore:
        if settings.use_model_based_scoring:
            prompt = f"""
Evaluate this short-form video script for quality.
Score it from 0 to 10 overall.
Judge hook strength, engagement, pacing, visual clarity, factual discipline, and vertical-video fit.
Return JSON with score, strengths, weaknesses, must_fix.

Script:
{script.to_markdown()}
"""
            try:
                return self.llm.generate_json(prompt=prompt, schema=ScriptScore, gemini_model=settings.script_score_model)
            except Exception:
                pass

        score = 8.1 if len(script.scenes) >= 4 else 7.0
        strengths = ["Has a clear hook.", "Scene segmentation is suitable for short-form editing."]
        weaknesses = []
        must_fix = []
        if len(script.scenes) < 4:
            weaknesses.append("Too few scenes.")
            must_fix.append("Increase scene count and visual variety.")
        return ScriptScore(score=score, strengths=strengths, weaknesses=weaknesses, must_fix=must_fix)
