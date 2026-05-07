from app.services.trends_provider import TrendsProvider
from app.schemas.video import TopicCandidate

class TopicAgent:
    def __init__(self) -> None:
        self.provider = TrendsProvider()

    async def run(self, niche: str) -> TopicCandidate:
        candidates = await self.provider.get_trending_topics(niche)
        candidates = sorted(candidates, key=lambda c: c.score, reverse=True)
        return candidates[0]
