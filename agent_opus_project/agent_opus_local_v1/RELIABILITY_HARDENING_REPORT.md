# Agent Opus Local Reliability Hardening Report

## Scope
This package applies the requested reliability-first refactor. No UI, dashboard, batch routes, or new user-facing media features were added.

## Implemented Pillars

### 1. Hardware & Resource Contention
- Added `app/utils/resource_gate.py` with `LocalResourceGate`.
- Ollama, Whisper, and FFmpeg paths now pass through the heavy-task gate.
- Added hardware preflight before job initialization:
  - rejects jobs below `MIN_FREE_RAM_GB`;
  - rejects jobs if disk is below the estimated media-artifact budget.
- FFmpeg thread usage is bounded via `FFMPEG_THREADS`.
- Whisper model loading is lazy/cached in `media_intelligence.py`.

### 2. State Reliability & Checkpointing
- Rewrote `app/services/checkpointer.py` to use atomic JSON writes:
  `.tmp` -> flush -> fsync -> `os.replace`.
- Added checkpoint backup recovery via `checkpoint.prev.json`.
- Added checkpoint schema versioning.
- Added `ArtifactManifest` with path, SHA-256, bytes, duration, provenance, warnings, and blocking errors.
- Orchestrator now reconstructs topic/research/script/assets/video state from checkpoint data instead of blindly restarting.

### 3. Silent Failures & Zombie Processes
- Rewrote FFmpeg execution in `app/utils/ffmpeg.py` using `subprocess.Popen(start_new_session=True)`.
- Added hard timeout and process-group kill with `os.killpg` fallback to `proc.kill()`.
- FFmpeg stderr is captured into `job_dir/logs/ffmpeg_*.stderr.log`.
- Media intelligence now returns typed `MediaAnalysisResult` instead of silently returning empty lists.

### 4. Concurrency & Race Conditions
- Added per-job non-blocking `FileLock` in `app/utils/job_locks.py`.
- `main.py` maps lock conflicts to HTTP 409.
- Removed global `umbrella` service instance; FastAPI now creates request-scoped orchestrators.
- FFmpeg concat files now use safe, relative paths and `-safe 1`.
- Added orphan temp-file cleanup in `app/utils/artifact_gc.py`.

### 5. Repair Loop Mechanics
- Video repair is capped at three attempts.
- Repair requires measurable score improvement.
- Artificial score bumping was removed from `repair_agent.py`.
- Scenes now have stable `scene_id` values.

### 6. Validation Rigor
- Critical schemas now use `ConfigDict(strict=True)`.
- Audio validator checks duration, bytes, RMS/energy, and provenance.
- Image validator checks bytes, dimensions, entropy, and provenance.
- Video validator samples frames to detect black/frozen video risk.
- Validators use two-tier output: blocking errors and warnings.

### 7. LLM Reliability & Fallbacks
- Added `LLM_MODE`: `local_only`, `local_first`, `cloud_allowed`.
- Gemini is disabled in `local_only` mode.
- Ollama calls enforce a prompt character budget before inference.
- Local JSON generation uses bounded repair strategy.
- Added deterministic `FakeLLMProvider` for tests.

### 8. Security & Safety
- Job IDs are validated with regex: `job_[a-f0-9]{10}`.
- Paths are checked to stay inside job/output roots.
- Narration is HTML-escaped before SSML wrapping.
- Checkpointer redacts secrets before saving request/result JSON.

### 9. Destructive Testing
- Added tests for:
  - job-id path traversal;
  - file-lock collision;
  - corrupt checkpoint fallback;
  - fake LLM provider;
  - FFmpeg timeout logging;
  - missing audio validation.

### 10. Strict Focus
- No UI, no dashboard, no batch processing, no multi-language expansion, and no new media types were added.

## Important Behavior Change
Fallback silence and placeholder images are now marked as invalid publishable artifacts. This is intentional. The old pipeline hid broken TTS/image generation behind fake files; the hardened pipeline fails loudly so bad videos are not silently compiled.

## Main Files Added
- `app/utils/resource_gate.py`
- `app/utils/ffmpeg.py`
- `app/utils/security.py`
- `app/utils/job_locks.py`
- `app/utils/artifact_gc.py`
- `app/services/validators/audio.py`
- `app/services/validators/image.py`
- `app/services/validators/video.py`
- `app/services/llm_router.py`
- `app/services/providers/base.py`
- `app/services/providers/fake.py`
- `tests/test_reliability_core.py`
- `tests/test_destructive_failures.py`

## Recommended First Verification Commands
```bash
pip install -r requirements.txt
pytest tests -q
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Use `LLM_MODE=local_only` when testing strict offline mode.
