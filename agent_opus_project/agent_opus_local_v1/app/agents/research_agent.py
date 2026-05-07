from __future__ import annotations

from app.config import settings
from app.schemas.video import ResearchPack, SourceItem
from app.services.llm_router import LLMRouter


class ResearchAgent:
    def __init__(self) -> None:
        self.llm = LLMRouter()

    async def run(self, topic: str) -> ResearchPack:
        prompt = f"""
You are a research agent for short-form factual video creation.
Research the topic below. If no web grounding is available, be conservative and clearly mark caveats.

Topic: {topic}

Requirements:
- Produce a concise summary.
- Provide 5 to 8 factual bullet points.
- Provide 2 to 4 risks or caveats.
- Provide 3 to 5 possible visual/story angles.
- Provide 3 to 6 sources from reputable publishers when available.
- For each source, include title, url, publisher, and why_used.
- Avoid invented facts.

Return strict JSON only.
"""
        try:
            return self.llm.generate_json(
                prompt=prompt,
                schema=ResearchPack,
                gemini_model=settings.research_model,
                use_google_search=True,
            )
        except Exception:
            return ResearchPack(
                topic=topic,
                summary=f"Research brief for {topic}.",
                facts=[
                    f"{topic} is a candidate topic that requires source validation before publication.",
                    "Production scripts should support each core factual claim with reputable sources.",
                    "The strongest short videos focus on one narrow question instead of a broad overview.",
                ],
                risks=["Facts may be incomplete without web grounding.", "Needs citation validation before publication."],
                angles=["Why this matters now", "What changed", "What happens next"],
                sources=[
                    SourceItem(
                        title="Source validation required",
                        url="https://example.com",
                        publisher="Local fallback",
                        why_used="Fallback source created because no LLM/search provider returned valid research.",
                    )
                ],
            )
