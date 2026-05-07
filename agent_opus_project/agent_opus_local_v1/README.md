# Gemini Video Orchestrator

This project is a production-oriented scaffold for an automated short-video pipeline that runs tasks in this order:

1. Trendy topic discovery
2. Research
3. Scriptwriter
4. Script scoring (redo if score < 8)
5. Text to speech
6. Generate images for every 10–15 seconds of script
7. Check image quality and scene-text alignment
8. Compile everything into one video
9. Score final video
10. Repair weak scenes and re-evaluate until score >= 7 or retry cap

## What changed in this improved build

- Added **Gemini-ready topic discovery** using Google Search grounding when configured.
- Added **Gemini-ready research generation** with structured JSON output.
- Added **Gemini-ready script generation** instead of pure hardcoded scene text.
- Added **model-based script scoring hooks** with a fallback heuristic.
- Added **Imagen image-generation hook** with a deterministic placeholder fallback.
- Added **model-based video scoring hooks** with a fallback heuristic.
- Added **job IDs** and a persisted `result.json` file per job.
- Preserved the working Google Cloud TTS + FFmpeg path.

## Why this architecture

Google's current stack supports the key pieces needed for this pipeline:

- Gemini supports **structured outputs** via JSON Schema and Pydantic, which is ideal for agent handoffs.
- Gemini supports **Grounding with Google Search**, which lets the model work with fresh web information and citations.
- Google Cloud Text-to-Speech supports **SSML**, including `<break>` tags for pauses.
- Imagen is available through the Gemini API for high-fidelity image generation.
- FFmpeg remains useful for deterministic composition and scene replacement even when generation is handled by models.

## Quick start

```bash
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload
```

## Example request

```bash
curl -X POST http://127.0.0.1:8000/jobs   -H "Content-Type: application/json"   -d '{
    "niche": "world affairs",
    "target_platform": "youtube_shorts",
    "duration_seconds": 60,
    "tone": "documentary"
  }'
```

## Environment

Required:
- `GEMINI_API_KEY`
- `GOOGLE_CLOUD_PROJECT`
- `GOOGLE_APPLICATION_CREDENTIALS`

Main runtime options:
- `OUTPUT_DIR`
- `FFMPEG_BIN`
- `DEFAULT_LANGUAGE_CODE`
- `DEFAULT_VOICE_NAME`
- `TOPIC_MODEL`
- `RESEARCH_MODEL`
- `SCRIPT_MODEL`
- `SCRIPT_SCORE_MODEL`
- `IMAGE_EVAL_MODEL`
- `VIDEO_SCORE_MODEL`
- `IMAGE_GENERATION_MODEL`
- `USE_GOOGLE_SEARCH_GROUNDING`
- `USE_MODEL_BASED_SCORING`
- `USE_IMAGEN_GENERATION`

## Current behavior

When Gemini and Imagen settings are configured, the project attempts to use them first.
If those calls fail, the scaffold still runs end-to-end using safe fallbacks so the pipeline remains testable.

## Next production upgrades

- Background queue and persistence (Redis/Postgres)
- Subtitle burn-in and motion graphics
- Sound-effect mixing and music ducking
- Signed asset storage
- Authentication and rate limiting
- Observability and tracing
