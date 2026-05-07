import math

def estimate_seconds_for_text(text: str, words_per_sec: float = 2.4) -> float:
    words = max(1, len(text.split()))
    return round(words / words_per_sec, 2)

def chunk_duration_boundaries(total_duration: int, target_chunk: int = 12) -> list[tuple[float, float]]:
    chunks = max(1, math.ceil(total_duration / target_chunk))
    duration_per = total_duration / chunks
    boundaries = []
    start = 0.0
    for _ in range(chunks):
        end = round(min(total_duration, start + duration_per), 2)
        boundaries.append((round(start, 2), end))
        start = end
    return boundaries
