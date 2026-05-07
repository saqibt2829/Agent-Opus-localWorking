from __future__ import annotations

from typing import List

from app.config import settings
from app.schemas.video import TopicCandidate
from app.services.gemini_client import GeminiClient
from pydantic import BaseModel


class TopicList(BaseModel):
    topics: List[TopicCandidate]


class TrendsProvider:
    """
    Provider abstraction for trendy topic discovery.

    Uses Gemini with Google Search grounding when configured.
    Falls back to sensible seeds if no API key is available.
    """

    def __init__(self) -> None:
        self.gemini = GeminiClient()

    async def get_trending_topics(self, niche: str) -> List[TopicCandidate]:
        if self.gemini.is_available():
            prompt = f"""
You are a trend analyst for short-form video automation.
Return 5 current, timely topics in the niche: {niche}.
Use real-time web information. Favor topics that are:
- fresh in the last 7 days when possible
- easy to explain in 45-90 seconds
- backed by multiple reputable sources
- visually strong for short video

Return strict JSON with a top-level field named topics.
Each topic needs:
- topic
- score (0-10)
- rationale
"""
            try:
                result = self.gemini.generate_json(
                    model=settings.topic_model,
                    prompt=prompt,
                    schema=TopicList,
                    use_google_search=True,
                )
                if result.topics:
                    return sorted(result.topics, key=lambda c: c.score, reverse=True)
            except Exception:
                pass

        return [
            TopicCandidate(
                topic=f"Latest developments in {niche}",
                score=8.7,
                rationale="Broad, current, and likely to have multiple fresh sources.",
            ),
            TopicCandidate(
                topic=f"Emerging controversy in {niche}",
                score=8.2,
                rationale="High engagement potential, but requires stronger source vetting.",
            ),
            TopicCandidate(
                topic=f"Breakthrough story in {niche}",
                score=8.0,
                rationale="Strong narrative potential for a short explainer.",
            ),
        ]
