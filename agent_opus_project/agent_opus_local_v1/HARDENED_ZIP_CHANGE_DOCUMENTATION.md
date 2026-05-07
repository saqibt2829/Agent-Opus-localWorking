# Agent Opus Local — Hardened Reliability Zip Change Documentation

**Document purpose:** This Markdown file documents the reliability changes made inside the hardened project zip: `agent_opus_local_v1_hardened_reliability.zip`.

**Project root inside zip:** `agent_opus_local_v1/`

**Documentation status:** This document explains what changed, where the change lives, why it was added, how it affects the workflow, and what still needs to be verified locally.

---

## 1. Executive Summary

The hardened zip changes the project from a **fragile happy-path AI video prototype** into a more serious **local-first, reliability-aware video orchestration pipeline**.

The older project could run a normal pipeline, but it had dangerous failure modes:

- Ollama existed but was not strongly enforced as the primary provider.
- Checkpoints could be corrupted because JSON writes were not fully atomic.
- FFmpeg could hang or leave child processes behind.
- Silent audio and placeholder images could be treated as valid assets.
- Concurrent jobs could touch the same checkpoint or output folder.
- LLM JSON outputs could be accepted too loosely.
- Repair loops could waste resources without proving improvement.
- The project had very little proof that failure handling worked.

The hardened zip addresses those risks by adding:

- local-first LLM configuration and routing,
- hardware preflight checks,
- global resource gating,
- per-job file locking,
- strict checkpoint schemas,
- atomic JSON writes with backup recovery,
- content-addressed artifact manifests,
- hardened FFmpeg process execution,
- audio/image/video validators,
- prompt budgeting,
- bounded repair behavior,
- path-safety utilities,
- secret redaction,
- artifact garbage collection,
- initial reliability/destructive tests.

The biggest philosophy change is:

> **Old behavior:** Try to finish even if artifacts are fake or weak.  
> **New behavior:** Fail loudly rather than silently produce a broken video.

---

## 2. High-Level Before vs. After

### 2.1 Before the hardening pass

The earlier workflow was approximately:

```text
User request
→ run topic/research/script agents
→ often depend on Gemini/cloud path
→ generate TTS or fallback silence
→ generate images or placeholders
→ compile with FFmpeg
→ save checkpoint/result
→ maybe repair
```

Main reliability problems:

| Area | Previous weakness |
|---|---|
| LLM provider | Local Ollama support existed but was not the clearly enforced default path. |
| Resource pressure | Ollama, Whisper, and FFmpeg could overlap and overload the machine. |
| Checkpointing | JSON writes could corrupt if the process crashed mid-write. |
| FFmpeg | Naive subprocess use could hang or leave processes running. |
| Validation | Existence/duration checks could accept useless media. |
| Repair | Repair could retry without strict improvement checks. |
| Security | Job IDs and paths needed stronger containment rules. |
| Tests | Failure modes were mostly unproven. |

### 2.2 After the hardening pass

The hardened workflow is closer to:

```text
User request
→ strict request validation
→ hardware preflight
→ job ID creation or safe resume ID validation
→ per-job lock acquisition
→ atomic checkpoint create/load
→ DAG-aware stage execution
→ local-first LLM route
→ resource-gated heavy operations
→ artifact validation before checkpointing
→ manifest storage with hash/provenance
→ hardened FFmpeg compile
→ video validation and scoring
→ bounded repair only when improvement is possible
→ atomic result write
→ cleanup on failure
```

The new system is designed to **protect the user’s machine and protect the job state** before it tries to produce output.

---

## 3. Top-Level Directory Changes

The hardened zip contains these major areas:

```text
agent_opus_local_v1/
├── app/
│   ├── agents/
│   ├── services/
│   ├── schemas/
│   ├── utils/
│   ├── config.py
│   └── main.py
├── tests/
├── outputs/
├── README.md
├── AGENT_OPUS_LOCAL_CHANGES.md
├── RELIABILITY_HARDENING_REPORT.md
├── requirements.txt
└── .env.example
```

The most important hardening work is inside:

```text
app/config.py
app/main.py
app/agents/umbrella.py
app/services/checkpointer.py
app/services/local_llm.py
app/services/llm_router.py
app/services/video_compiler.py
app/services/validators/
app/schemas/state.py
app/schemas/video.py
app/utils/resource_gate.py
app/utils/ffmpeg.py
app/utils/job_locks.py
app/utils/security.py
app/utils/artifact_gc.py
tests/
```

---

## 4. Reliability Pillars Implemented

### 4.1 Pillar 1 — Resource Management

**Files involved:**

```text
app/config.py
app/utils/resource_gate.py
app/services/local_llm.py
app/utils/ffmpeg.py
app/services/media_intelligence.py
```

**What changed:**

- Added configurable RAM and disk thresholds.
- Added a `LocalResourceGate` for heavy local processes.
- Added hardware preflight before starting a full job.
- Routed Ollama and FFmpeg through the global heavy-operation gate.
- Added FFmpeg thread control.

**Why it matters:**

Local video jobs are not like simple chatbot prompts. Ollama inference, Whisper transcription, and FFmpeg encoding can each spike CPU/RAM/VRAM. Running them together can freeze a personal computer. The new design makes the pipeline conservative: one heavy operation at a time by default.

**Workflow effect:**

Before a job begins, the system checks whether the machine has enough RAM and disk. During the job, heavy tasks are gated so they do not pile up.

---

### 4.2 Pillar 2 — Atomic State and Checkpointing

**Files involved:**

```text
app/services/checkpointer.py
app/schemas/state.py
app/agents/umbrella.py
```

**What changed:**

- Replaced direct JSON writing with atomic writes.
- Added `.tmp` write pattern.
- Added `flush()` and `os.fsync()` before replacement.
- Added `os.replace()` as the commit point.
- Added `checkpoint.prev.json` backup recovery.
- Added checkpoint schema versioning.
- Added content-addressed artifact manifests.

**Why it matters:**

A video pipeline may run for several minutes or longer. If the program crashes while writing the checkpoint, the entire job can be lost. Atomic writes make checkpoint commits much safer.

**Workflow effect:**

The orchestrator can now resume more safely. If the primary checkpoint is corrupt, the checkpointer attempts to recover from `checkpoint.prev.json`.

---

### 4.3 Pillar 3 — FFmpeg Safety

**Files involved:**

```text
app/utils/ffmpeg.py
app/services/video_compiler.py
app/agents/video_compile_agent.py
```

**What changed:**

- Replaced naive FFmpeg execution with `subprocess.Popen`.
- Added `start_new_session=True`.
- Added hard timeout behavior.
- Added process-group kill using `os.killpg` where possible.
- Added fallback `proc.kill()` if process-group kill fails.
- Captured FFmpeg stderr into job log files.
- Added safe concat file generation using relative paths.
- Added `-safe 1` for concat mode.
- Added thread limiting through `settings.ffmpeg_threads`.

**Why it matters:**

FFmpeg is powerful but can hang on corrupt input, bad codecs, broken concat lists, or malformed media. If FFmpeg hangs and is not killed properly, it can keep consuming resources after the job fails.

**Workflow effect:**

Video compile steps now fail with useful logs instead of hanging indefinitely. Failed FFmpeg commands write logs under:

```text
outputs/<job_id>/logs/ffmpeg_<label>.stderr.log
```

---

### 4.4 Pillar 4 — Strict Validation

**Files involved:**

```text
app/services/validators/audio.py
app/services/validators/image.py
app/services/validators/video.py
app/schemas/state.py
app/schemas/video.py
app/agents/tts_agent.py
app/agents/image_agent.py
app/agents/umbrella.py
```

**What changed:**

- Added `ValidationReport` with two tiers:
  - `blocking_errors`
  - `warnings`
- Audio validator now checks:
  - file existence,
  - byte size,
  - duration,
  - RMS/energy,
  - fallback/silence provenance.
- Image validator now checks:
  - file existence,
  - byte size,
  - dimensions,
  - entropy/visual complexity,
  - placeholder/fallback provenance.
- Video validator now checks:
  - file existence,
  - byte size,
  - duration,
  - frame count,
  - dimensions,
  - sampled brightness,
  - black-frame risk,
  - frozen-frame warning.
- Critical schemas use stricter Pydantic settings.

**Why it matters:**

The old pipeline could accept artifacts that technically existed but were unusable. The new validators inspect content, not just file presence.

**Workflow effect:**

Artifacts are validated before being recorded into the checkpoint. If an artifact has blocking errors, it does not become a trusted output.

---

### 4.5 Pillar 5 — LLM Provider Discipline

**Files involved:**

```text
app/config.py
app/services/local_llm.py
app/services/llm_router.py
app/services/providers/base.py
app/services/providers/fake.py
app/services/gemini_client.py
app/agents/research_agent.py
app/agents/script_agent.py
app/agents/script_score_agent.py
```

**What changed:**

- Made Ollama the configured default provider.
- Added `llm_mode` concept:
  - `local_only`
  - `local_first`
  - `cloud_allowed`
- Added prompt character budgeting before Ollama calls.
- Added a bounded JSON repair strategy.
- Added `FakeLLMProvider` for deterministic tests.
- Moved agents toward a shared router pattern.

**Why it matters:**

Local-first systems must not silently become cloud-first when the local model fails. The new router makes provider behavior more explicit and easier to test.

**Workflow effect:**

The pipeline attempts local Ollama calls first under local-first settings. If strict offline mode is enabled and Ollama is unavailable, the system fails clearly instead of silently using cloud.

---

### 4.6 Pillar 6 — Concurrency and Job Isolation

**Files involved:**

```text
app/utils/job_locks.py
app/main.py
app/agents/umbrella.py
```

**What changed:**

- Added per-job file locks using `filelock`.
- Lock acquisition is non-blocking.
- Concurrent access to the same job returns a conflict instead of corrupting files.
- FastAPI maps `JobAlreadyRunningError` to HTTP `409`.
- The API creates a request-scoped `VideoAgentUmbrella` instead of a risky global mutable instance.

**Why it matters:**

If two requests resume the same job at the same time, they can overwrite the same checkpoint and media files. Per-job locks prevent that class of corruption.

**Workflow effect:**

A second attempt to run or resume the same job is rejected immediately.

---

### 4.7 Pillar 7 — Security and Path Safety

**Files involved:**

```text
app/utils/security.py
app/schemas/api.py
app/services/checkpointer.py
app/utils/ffmpeg.py
app/services/video_compiler.py
```

**What changed:**

- Added strict job ID validation: `job_[a-f0-9]{10}`.
- Added path containment checks with `ensure_inside_root()`.
- Added secret redaction before saving checkpoints/results.
- Added SSML text escaping helper.
- Added safe path logic around media compilation.

**Why it matters:**

Local pipelines write files. Any user-controlled ID or path must be contained so the project cannot accidentally write outside its output directory.

**Workflow effect:**

Unsafe job IDs and paths are rejected early.

---

### 4.8 Pillar 8 — Artifact Garbage Collection

**Files involved:**

```text
app/utils/artifact_gc.py
app/agents/umbrella.py
```

**What changed:**

- Added cleanup helper for orphaned temporary files.
- On pipeline failure, the orchestrator can clean temp artifacts while keeping logs and checkpoint files.

**Why it matters:**

Video workflows create many temporary files. Failed jobs can quietly consume disk space.

**Workflow effect:**

When a job fails, the system performs cleanup instead of leaving every temporary artifact behind.

---

### 4.9 Pillar 9 — Bounded Repair

**Files involved:**

```text
app/agents/repair_agent.py
app/agents/umbrella.py
app/schemas/video.py
```

**What changed:**

- Repair is capped at three attempts.
- Repair must show measurable improvement.
- Artificial score boosting was removed.
- Scene IDs were added to reduce dependence on mutable scene numbers.

**Why it matters:**

Repair loops can become resource-burning loops if they retry without improvement.

**Workflow effect:**

The system repairs only weak scenes and stops when progress is not happening.

---

### 4.10 Pillar 10 — Reliability Testing

**Files involved:**

```text
tests/test_reliability_core.py
tests/test_destructive_failures.py
```

**What changed:**

Added initial tests for:

- job ID path traversal rejection,
- file-lock collision,
- corrupt checkpoint fallback,
- fake LLM provider fixtures,
- FFmpeg timeout logging,
- missing audio rejection.

**Why it matters:**

Reliability claims need tests. These are not a complete test suite, but they establish the pattern for proving critical behavior.

**Workflow effect:**

The project now has a starting point for regression testing before future edits.

---

## 5. Detailed File-by-File Documentation

## 5.1 `app/config.py`

### Purpose

Central runtime configuration for API keys, output paths, scoring thresholds, resource limits, LLM behavior, and media settings.

### Important changes

Added reliability and local-first controls:

```python
min_free_ram_gb = 6.0
min_free_disk_gb = 5.0
disk_gb_per_video_second = 0.05
max_parallel_heavy_tasks = 1
ffmpeg_threads = max(1, (os.cpu_count() or 2) // 2)
ffmpeg_timeout_seconds = 600
```

Added local LLM controls:

```python
llm_mode = "local_first"
llm_provider = "ollama"
ollama_base_url = "http://127.0.0.1:11434"
ollama_model = "llama3.1:8b"
ollama_prompt_char_limit = 12000
```

### Effect on workflow

The pipeline now defaults toward local Ollama usage and uses explicit hardware safety limits. It also has tunable FFmpeg and artifact validation settings.

### What to verify locally

- Ollama is installed.
- The configured model exists:

```bash
ollama pull llama3.1:8b
```

- `.env` values override defaults when needed.

---

## 5.2 `app/main.py`

### Purpose

FastAPI entry point for health check, job execution, and single-agent execution.

### Important changes

- Creates `VideoAgentUmbrella()` per request.
- Maps reliability exceptions to correct HTTP codes:
  - `JobAlreadyRunningError` → 409
  - `HardwarePreflightError` → 422
  - `SecurityError` → 400

### Effect on workflow

API-level failures become more specific and easier to debug. A concurrent job collision is no longer a mysterious server error.

---

## 5.3 `app/schemas/api.py`

### Purpose

Defines API request models.

### Important changes

- Uses strict Pydantic configuration.
- Adds validation for `resume_job_id`.
- Limits video duration range.

### Effect on workflow

Bad resume IDs are rejected before they reach file paths or checkpoint logic.

---

## 5.4 `app/schemas/state.py`

### Purpose

Defines durable state models for long-running jobs.

### Important changes

Added:

- `JobStage`
- `ArtifactManifest`
- `ValidationReport`
- `StageRecord`
- strict `JobCheckpoint`

### Important models

`ArtifactManifest` stores:

```text
path
sha256
bytes
generated_by
duration_seconds
media_type
blocking_errors
warnings
```

`ValidationReport` stores:

```text
valid
blocking_errors
warnings
metadata
```

### Effect on workflow

Checkpoints now store meaningful state instead of naked paths. Resume can reason about what was generated and whether it was valid.

---

## 5.5 `app/schemas/video.py`

### Purpose

Defines typed video-domain objects such as topic candidates, research packs, script plans, scene assets, and video scores.

### Important changes

- Added strict base model behavior.
- Added stable `scene_id` to `Scene`.
- Added `scene_id` and provenance fields to `SceneAsset`.
- Added blocking errors and warnings to scene assets.
- Added `weak_scene_ids` to `VideoScore`.

### Effect on workflow

Repair and scoring can become scene-aware instead of depending only on scene numbers.

---

## 5.6 `app/services/checkpointer.py`

### Purpose

Responsible for creating, saving, loading, recovering, and updating job checkpoints.

### Important changes

#### Atomic writes

The new `_atomic_write()` method writes a temp file, flushes data, fsyncs it to disk, and then replaces the final path.

```python
tmp = path.with_suffix(path.suffix + ".tmp")
with open(tmp, "w", encoding="utf-8") as handle:
    handle.write(content)
    handle.flush()
    os.fsync(handle.fileno())
os.replace(tmp, path)
```

#### Backup recovery

Before saving a new checkpoint, the old checkpoint is saved to:

```text
checkpoint.prev.json
```

If the primary checkpoint is unreadable, load attempts the backup.

#### Artifact manifest creation

The checkpointer now builds artifact manifests with:

- validated path,
- SHA-256 hash,
- file size,
- duration,
- generated-by provenance,
- validation warnings/errors.

### Effect on workflow

This makes checkpointing safer and prevents invalid artifacts from being trusted.

---

## 5.7 `app/utils/resource_gate.py`

### Purpose

Protects the local machine from resource overload.

### Important changes

Added:

- `ResourceBudget`
- `HardwarePreflightError`
- `LocalResourceGate`
- `global_resource_gate`
- `run_hardware_preflight()`

### Effect on workflow

Before a job begins, RAM and disk are checked. During heavy operations, a global gate prevents multiple heavy local tasks from running at the same time.

### Heavy tasks protected

```text
Ollama inference
FFmpeg encoding
Whisper/media intelligence hooks
```

---

## 5.8 `app/utils/ffmpeg.py`

### Purpose

Executes FFmpeg safely.

### Important changes

- Uses `subprocess.Popen` instead of a simple `subprocess.run` pattern.
- Uses `start_new_session=True`.
- Uses timeout-based process-group kill.
- Captures stderr logs.
- Writes logs to `job_dir/logs/`.
- Uses `global_resource_gate`.
- Adds `safe_concat_file()`.

### Effect on workflow

The video pipeline now has safer failure behavior. If FFmpeg hangs, it is killed and a useful error log is saved.

---

## 5.9 `app/services/video_compiler.py`

### Purpose

Converts scene image/audio pairs into clips and concatenates clips into final video.

### Important changes

- Uses hardened `run_ffmpeg()` wrapper.
- Validates paths stay inside job directory.
- Uses bounded FFmpeg threads.
- Uses safe concat manifest.
- Uses `-safe 1`.

### Effect on workflow

The compile stage is now safer, more debuggable, and less likely to escape its job directory.

---

## 5.10 `app/utils/security.py`

### Purpose

Centralizes job ID validation, path safety, SSML escaping, and secret redaction.

### Important changes

Added:

```text
validate_job_id()
ensure_inside_root()
escape_ssml_text()
redact_secrets()
```

### Effect on workflow

- Invalid job IDs are rejected.
- Artifact paths must remain under the job/output root.
- Secrets are redacted before checkpoint/result writing.
- Narration text can be safely wrapped in SSML.

---

## 5.11 `app/utils/job_locks.py`

### Purpose

Prevents two processes from running/resuming the same job simultaneously.

### Important changes

- Uses `FileLock`.
- Uses non-blocking lock acquisition.
- Raises `JobAlreadyRunningError` on conflict.

### Effect on workflow

A second request for the same job is rejected instead of corrupting checkpoint files.

---

## 5.12 `app/utils/artifact_gc.py`

### Purpose

Cleans temporary artifacts from failed jobs.

### Important changes

- Adds cleanup helper for temporary files.
- Keeps logs and durable state when configured.

### Effect on workflow

Failed jobs are less likely to fill the hard drive with old temp files.

---

## 5.13 `app/services/local_llm.py`

### Purpose

Ollama-backed local LLM adapter plus deterministic fake provider.

### Important changes

- Adds prompt budget enforcement.
- Uses the global resource gate for Ollama calls.
- Adds strict availability behavior for `local_only` mode.
- Adds bounded JSON repair logic.
- Adds `FakeLLMProvider` for tests.

### Effect on workflow

Local model calls are safer and more predictable. Oversized prompts fail early instead of producing malformed JSON.

---

## 5.14 `app/services/llm_router.py`

### Purpose

Selects between local Ollama and Gemini.

### Important changes

- Tries Ollama first when local mode is active.
- Fails loudly in `local_only` mode if Ollama is unavailable.
- Falls back to Gemini only when allowed and available.

### Effect on workflow

The LLM pathway is more honest. The system should no longer quietly claim local-first behavior while always depending on cloud.

---

## 5.15 `app/services/providers/base.py` and `app/services/providers/fake.py`

### Purpose

Defines a provider protocol and exposes a fake provider for deterministic tests.

### Effect on workflow

Future agents and tests can depend on a common provider interface instead of directly calling a specific model provider.

---

## 5.16 `app/services/validators/audio.py`

### Purpose

Checks whether audio is publishable.

### Important changes

- Uses `ffprobe` for duration.
- Uses FFmpeg raw PCM decode for RMS energy calculation.
- Rejects missing, tiny, zero-duration, silent, or fallback-provenance audio.

### Effect on workflow

Silent audio is no longer considered valid just because it exists.

---

## 5.17 `app/services/validators/image.py`

### Purpose

Checks whether images are usable.

### Important changes

- Checks file size.
- Checks dimensions.
- Calculates entropy.
- Rejects placeholder/fallback provenance.
- Distinguishes warnings from blockers.

### Effect on workflow

The system is less likely to compile a video with blank or fake scene images.

---

## 5.18 `app/services/validators/video.py`

### Purpose

Checks whether final videos are usable.

### Important changes

- Uses OpenCV when available.
- Checks duration, frame count, dimensions, sampled brightness, and frozen-frame risk.
- Flags black videos as blocking.
- Warns about still/frozen content.

### Effect on workflow

A generated MP4 must contain meaningful visual content, not just be an openable file.

---

## 5.19 `app/services/media_intelligence.py`

### Purpose

Provides media analysis hooks for transcription and scene detection.

### Important changes

- Uses typed media-analysis result patterns.
- Avoids silently returning unstructured empty lists.
- Supports degraded results and explicit errors.

### Effect on workflow

Media-intelligence failures are easier to diagnose and less likely to be mistaken as valid empty output.

---

## 5.20 `app/agents/umbrella.py`

### Purpose

Top-level orchestrator for the full Agent Opus Local pipeline.

### Important changes

The orchestrator now handles:

- hardware preflight,
- job ID creation/validation,
- job directory creation,
- per-job locking,
- checkpoint create/load,
- DAG-aware resume,
- stage-by-stage execution,
- artifact validation,
- manifest persistence,
- bounded script retries,
- bounded video repair,
- failure cleanup,
- final result writing.

### Effect on workflow

This is the center of the reliability transformation. The pipeline is no longer just a linear script; it is a recoverable staged workflow.

---

## 5.21 `app/agents/tts_agent.py`

### Purpose

Generates per-scene voiceover audio.

### Important changes

- Records audio provenance from `TTSService`.
- Validates audio immediately.
- Stores validation errors/warnings in `SceneAsset`.

### Effect on workflow

Bad audio is detected before video compilation.

---

## 5.22 `app/agents/image_agent.py`

### Purpose

Generates and scores scene images.

### Important changes

- Records image provenance.
- Validates generated image.
- Adds validation errors/warnings to each scene asset.
- Updates alignment and quality scores.

### Effect on workflow

Bad or placeholder visual assets are identified early.

---

## 5.23 `app/agents/repair_agent.py`

### Purpose

Regenerates weak scene images.

### Important changes

- Repairs only weak scenes.
- Uses improved prompts for weak scenes.
- Re-validates repaired images.
- Re-scores objectively.
- Does not artificially boost scores.

### Effect on workflow

Repair is more targeted and less deceptive.

---

## 5.24 `app/agents/video_compile_agent.py`

### Purpose

Coordinates compilation from assets into video.

### Effect on workflow

This agent now benefits from the safer `VideoCompiler` underneath.

---

## 5.25 `app/agents/video_score_agent.py`

### Purpose

Scores the video and identifies weak scenes.

### Effect on workflow

Weak scenes can feed bounded repair logic instead of forcing the whole job to regenerate.

---

## 5.26 `requirements.txt`

### Purpose

Defines required dependencies.

### Important additions

The hardened zip includes dependencies for:

```text
FastAPI runtime
Pydantic settings
Ollama
Pillow
OpenCV
filelock
psutil
pytest
```

### Effect on workflow

These packages support local model use, media validation, locking, resource checking, and testing.

---

## 5.27 `tests/test_reliability_core.py`

### Purpose

Initial reliability tests for core non-media functions.

### Tests included

- job ID blocks path traversal,
- file lock rejects concurrent resume,
- checkpointer recovers from corrupt primary checkpoint,
- fake LLM provider returns strict fixture.

### Effect on workflow

These tests prove that some of the new reliability behavior works independently from the full video pipeline.

---

## 5.28 `tests/test_destructive_failures.py`

### Purpose

Initial destructive tests for failure behavior.

### Tests included

- FFmpeg timeout hard-fails and logs.
- Missing audio is rejected.

### Effect on workflow

This starts proving that failure paths fail safely instead of silently.

---

## 6. Full Workflow After the Hardening Pass

Below is the intended end-to-end workflow in the hardened zip.

```text
1. POST /jobs receives a JobRequest.
2. FastAPI creates a request-scoped VideoAgentUmbrella.
3. Orchestrator runs hardware preflight.
4. If resume_job_id exists, it validates the ID.
5. Job directory is created or loaded.
6. A per-job file lock is acquired.
7. Checkpoint is created or loaded.
8. Pipeline reconstructs completed stage outputs from checkpoint data.
9. Topic stage runs or loads existing topic.
10. Research stage runs or loads existing research.
11. Script stage runs with bounded retries.
12. Script score stage runs.
13. TTS stage generates audio per scene.
14. Audio validator checks duration, RMS, and provenance.
15. Audio manifests are saved only if validation passes.
16. Image stage generates images per scene.
17. Image validator checks bytes, dimensions, entropy, and provenance.
18. Image manifests are saved only if validation passes.
19. Weak images are repaired if scores are low.
20. FFmpeg compiles scene clips and final video through the safe wrapper.
21. Video validator samples output frames.
22. Video score agent scores final video.
23. Bounded video repair runs only if weak scenes exist and progress improves.
24. Checkpoint is marked completed or completed_with_warnings.
25. result.json is atomically written.
26. Lock is released.
```

---

## 7. What Changed in Project Behavior

### 7.1 Bad inputs fail earlier

If the machine has too little RAM or disk, the job should be rejected before creating lots of artifacts.

### 7.2 Fallback artifacts are no longer trusted

Silent audio and placeholder images are treated as non-publishable.

### 7.3 Checkpoints are safer

Checkpoint writes are atomic and backup recovery exists.

### 7.4 FFmpeg is controlled

FFmpeg cannot run forever without timeout handling.

### 7.5 Resume is more meaningful

The orchestrator reloads previous outputs from checkpoint data rather than restarting everything blindly.

### 7.6 Concurrency is safer

Only one process can operate on a given job directory at a time.

---

## 8. How to Run and Verify Locally

### 8.1 Install dependencies

```bash
cd agent_opus_local_v1
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

On macOS/Linux:

```bash
cd agent_opus_local_v1
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### 8.2 Install system tools

You need:

```text
FFmpeg
ffprobe
Ollama
```

Verify:

```bash
ffmpeg -version
ffprobe -version
ollama --version
```

### 8.3 Start Ollama and pull the model

```bash
ollama serve
ollama pull llama3.1:8b
```

If your computer is weak, use a smaller model and update `.env`:

```text
OLLAMA_MODEL=llama3.1:8b
```

or change to a lighter model available on your machine.

### 8.4 Run tests

```bash
pytest tests -q
```

Expected goal:

```text
All current tests pass.
```

### 8.5 Start the API

```bash
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

### 8.6 Test health endpoint

```bash
curl http://127.0.0.1:8000/health
```

Expected:

```json
{"ok": true}
```

---

## 9. Important Environment Variables

Recommended `.env` values:

```text
LLM_MODE=local_first
LLM_PROVIDER=ollama
OLLAMA_BASE_URL=http://127.0.0.1:11434
OLLAMA_MODEL=llama3.1:8b
OLLAMA_PROMPT_CHAR_LIMIT=12000
MIN_FREE_RAM_GB=6.0
MIN_FREE_DISK_GB=5.0
FFMPEG_TIMEOUT_SECONDS=600
```

For strict offline testing:

```text
LLM_MODE=local_only
LLM_PROVIDER=ollama
GEMINI_API_KEY=
```

---

## 10. Known Limitations

This hardening pass is important, but it does not mean the project is fully production-ready yet.

### 10.1 Still needs full local runtime testing

The project must be tested on the actual computer where it will run.

You still need to verify:

- Ollama model loads successfully.
- FFmpeg works from Python.
- ffprobe works.
- OpenCV can open generated MP4 files.
- Pillow can open generated images.
- All tests pass.
- A full end-to-end job completes.
- Resume works after interruption.

### 10.2 Test coverage is still small

Current tests are only the beginning. The project still needs:

- more checkpointer tests,
- more FFmpeg tests,
- validator tests with real sample audio/image/video,
- API tests,
- full pipeline integration tests,
- crash-resume tests,
- low-disk simulation tests,
- local-only LLM tests.

### 10.3 Media intelligence still needs deeper proof

The media intelligence layer has typed result behavior, but full Whisper/scene-detection quality still needs real sample media testing.

### 10.4 Real image quality remains a hard problem

Validators can reject bad images, but generating high-quality images locally or through a provider remains a separate capability challenge.

---

## 11. Verification Checklist

Use this checklist after extracting the zip.

### Setup

- [ ] Python virtual environment created.
- [ ] Dependencies installed.
- [ ] FFmpeg installed.
- [ ] ffprobe installed.
- [ ] Ollama installed.
- [ ] Ollama model pulled.
- [ ] `.env` configured.

### Reliability checks

- [ ] `pytest tests -q` passes.
- [ ] Health endpoint works.
- [ ] Invalid job ID is rejected.
- [ ] Concurrent same-job lock returns conflict.
- [ ] Corrupt checkpoint falls back to backup.
- [ ] FFmpeg timeout creates a stderr log.
- [ ] Missing audio is rejected.

### Full pipeline checks

- [ ] One simple job completes.
- [ ] `checkpoint.json` exists.
- [ ] `checkpoint.prev.json` appears after multiple saves.
- [ ] `result.json` exists.
- [ ] Audio artifacts have manifests.
- [ ] Image artifacts have manifests.
- [ ] Output video validates.
- [ ] Logs are created for FFmpeg.

---

## 12. Next Recommended Code Work

### Priority 1 — Run and fix local installation issues

Before adding new features, run the zip on your computer and capture exact errors.

### Priority 2 — Expand tests

Add at least:

```text
tests/test_audio_validator_real_samples.py
tests/test_image_validator_real_samples.py
tests/test_video_validator_real_samples.py
tests/test_api_jobs.py
tests/test_resume_after_failure.py
tests/test_llm_router_modes.py
```

### Priority 3 — Strengthen provider capabilities

The router should eventually expose provider capabilities:

```text
json_mode
vision
web_grounding
max_context
local_available
cloud_allowed
```

### Priority 4 — More complete DAG resume verification

Every stage should verify both:

```text
logical checkpoint data
physical artifact manifest
```

### Priority 5 — Better operational logs

Add structured logs for:

```text
stage start/end
stage duration
resource budget
provider used
artifact validation
repair attempts
```

---

## 13. Quick Reference: Change Map

| File | Main change | Workflow effect |
|---|---|---|
| `app/config.py` | Local-first/resource settings | Controls Ollama, RAM, disk, FFmpeg, validation thresholds |
| `app/main.py` | Reliability-aware API errors | Converts locks/preflight/security failures into clear HTTP errors |
| `app/agents/umbrella.py` | DAG-aware reliable orchestrator | Adds preflight, locks, checkpoints, validation, repair, cleanup |
| `app/services/checkpointer.py` | Atomic writes + manifests | Safer resume and artifact integrity |
| `app/schemas/state.py` | Strict checkpoint/artifact models | Prevents bad state from being accepted silently |
| `app/schemas/video.py` | Strict video models + scene IDs | Better scoring/repair targeting |
| `app/utils/resource_gate.py` | Heavy-task scheduling + preflight | Protects local machine from overload |
| `app/utils/ffmpeg.py` | Safe FFmpeg execution | Prevents hangs and captures errors |
| `app/utils/job_locks.py` | Per-job lock | Prevents concurrent job corruption |
| `app/utils/security.py` | Job/path/secret safety | Blocks path traversal and secret leakage |
| `app/utils/artifact_gc.py` | Temp cleanup | Reduces disk bloat after failures |
| `app/services/local_llm.py` | Ollama prompt budget + JSON repair | Makes local LLM behavior safer |
| `app/services/llm_router.py` | Local-first routing | Makes provider choice explicit |
| `app/services/validators/audio.py` | Audio content inspection | Rejects missing/silent/fallback audio |
| `app/services/validators/image.py` | Image content inspection | Rejects placeholder-like images |
| `app/services/validators/video.py` | Video frame inspection | Rejects black/broken video |
| `app/services/video_compiler.py` | Hardened compile path | Uses safe FFmpeg wrapper and path checks |
| `tests/` | Initial reliability tests | Starts proving failure handling |

---

## 14. Bottom Line

The hardened zip makes a major reliability jump. It does not merely add comments or documentation; it changes how the system accepts jobs, runs heavy processes, writes state, validates artifacts, compiles video, handles repair, and responds to failure.

The project is now much closer to a serious local-first video automation system because it has begun enforcing these rules:

```text
Do not start doomed jobs.
Do not run heavy local processes recklessly.
Do not trust fake media artifacts.
Do not let FFmpeg hang forever.
Do not write corrupt checkpoints.
Do not resume blindly.
Do not let two jobs corrupt the same files.
Do not let local-first silently become cloud-first.
Do not call broken output successful.
```

The next stage is execution on your personal computer: install dependencies, run the tests, start the API, run one small job, interrupt/resume it, and document every error so the remaining issues can be fixed one by one.


---

# Addendum: Forensic Follow-Up Fixes

A second forensic review package (`files(2).zip`) identified remaining gaps in the first hardened build. Those fixes are documented in `FORENSIC_FIXES_APPLIED.md` and include:

- Ollama server/model checks during hardware preflight.
- Expanded resource-gate coverage for TTS, image generation, repair, and scene detection.
- Agent-level timeouts via the umbrella orchestrator.
- Stricter FFmpeg concat-file validation and read-only concat manifests.
- Checkpoint save retry and quarantine of invalid artifacts.
- Stronger bounded Ollama JSON generation.
- Additional destructive tests.

