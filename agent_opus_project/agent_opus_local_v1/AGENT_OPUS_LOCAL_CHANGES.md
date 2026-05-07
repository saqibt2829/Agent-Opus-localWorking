# Agent Opus Local v1 - Change Notes

This package is one step closer to a local Agent Opus-style system.

## Added

- `app/schemas/state.py` - durable workflow state models.
- `app/services/checkpointer.py` - JSON checkpoint/resume service.
- `app/services/local_llm.py` - Ollama adapter for local structured outputs.
- `app/services/media_intelligence.py` - Whisper/OpenCV/PySceneDetect placeholder for transcript, scene detection, and hook ranking.

## Changed

- `app/agents/umbrella.py` now checkpoints after every major node.
- `app/schemas/api.py` includes `resume_job_id`.
- `app/config.py` includes local-first settings: Ollama model, base URL, Whisper model, and scoring thresholds.
- `app/services/tts_service.py` now has a local-safe silent fallback when Google Cloud TTS is not configured.
- `requirements.txt` includes Ollama, OpenCV, PySceneDetect, and Whisper-related dependencies.

## Why these changes matter

The previous scaffold could run a linear pipeline, but it had weak recovery. A real video agent needs to resume after slow or expensive stages fail. These changes add durable state, predictable stage names, and local media-intelligence foundations.
