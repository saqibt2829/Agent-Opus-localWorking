# Forensic Follow-Up Fixes Applied

This document records the additional project changes made after reviewing the uploaded `files(2).zip` forensic delta package. The package identified remaining mission-readiness gaps after the first hardening pass. This update focuses only on reliability and runtime safety; it does not add UI features, new media types, or batch-processing features.

## Source Review Inputs

- `FORENSIC_DELTA_ANALYSIS.md`
- `BLEEDING_VULNERABILITIES_BRIEF.md`
- `DAY_1_TERMINAL_CHECKLIST.md`
- Current project zip: `agent_opus_local_v1_hardened_with_documentation(2).zip`

## Fix 1: Ollama Availability Is Now Checked During Preflight

**Files changed:**

- `app/utils/resource_gate.py`
- `app/services/local_llm.py`

**What changed:**

- Added `assert_ollama_ready()` to preflight logic.
- Preflight now checks both:
  - whether the Ollama server is reachable, and
  - whether the configured model is actually pulled/available.
- `LocalLLMClient.is_available()` no longer returns true just because the Python client object exists; it verifies model availability.

**Workflow effect:**

Before this change, a job could start and fail later when the first LLM call discovered Ollama was not running or the model was missing. Now the job is rejected immediately before topic/research/script work begins.

## Fix 2: Resource Gate Coverage Expanded

**Files changed:**

- `app/agents/tts_agent.py`
- `app/agents/image_agent.py`
- `app/agents/repair_agent.py`
- `app/services/media_intelligence.py`

**What changed:**

- TTS synthesis is now wrapped in `global_resource_gate.heavy("tts")`.
- Image generation is now wrapped in `global_resource_gate.heavy("image_generation")`.
- Image repair is now wrapped in `global_resource_gate.heavy("image_repair")`.
- Whisper transcription was already gated; scene detection is now also gated.

**Workflow effect:**

The pipeline is now much less likely to run Ollama, Whisper, image generation, TTS fallback, and FFmpeg at the same time. This directly reduces local OOM risk on weak personal computers.

## Fix 3: Individual Agent Calls Now Have Timeouts

**Files changed:**

- `app/config.py`
- `app/agents/umbrella.py`

**What changed:**

Added timeout settings:

```python
agent_timeout_seconds = 300
tts_timeout_seconds = 180
image_timeout_seconds = 180
llm_timeout_seconds = 180
```

Added `_with_timeout()` helper in the umbrella orchestrator, then wrapped topic, research, script generation, script scoring, TTS, image generation, image repair, video compilation, video scoring, and video repair calls.

**Workflow effect:**

If an external API, local model call, TTS step, image step, scoring stage, or repair step hangs, the job fails loudly instead of waiting forever.

## Fix 4: FFmpeg Concat File Hardening Improved

**File changed:**

- `app/utils/ffmpeg.py`

**What changed:**

- Added stricter concat-path validation.
- Rejects path traversal, absolute paths, newlines, null bytes, quote characters, and protocol-like paths.
- Concat file is generated using safe relative paths only.
- Existing read-only concat files are unlinked safely before regeneration.
- Concat file is marked read-only after creation where the OS allows it.

**Workflow effect:**

Malformed clip paths can no longer poison FFmpeg concat manifests or escape the job directory.

## Fix 5: Checkpoint Save and Invalid Artifact Handling Improved

**File changed:**

- `app/services/checkpointer.py`

**What changed:**

- Checkpoint save now retries atomic writes once before failing.
- Invalid artifacts with blocking validation errors are moved to `rejected_artifacts/` before the error is raised.
- Invalid artifacts are not assigned to the checkpoint artifact manifest.

**Workflow effect:**

The project now avoids checkpointing publishable references to bad artifacts. When validation rejects an audio/image/video file, the artifact is quarantined for debugging instead of remaining in the normal media path.

## Fix 6: Bounded JSON Generation Strengthened

**File changed:**

- `app/services/local_llm.py`

**What changed:**

- JSON generation now follows a true bounded 3-strike strategy:
  1. Direct schema-constrained generation.
  2. Repair with exact validation error.
  3. Minimal complete JSON generation from schema context.
- After attempt 3, the system fails loudly instead of looping or accepting invalid partial JSON.

**Workflow effect:**

This reduces local Ollama JSON failures without allowing infinite repair loops or silently accepting poisoned data.

## Fix 7: Requirements Updated

**File changed:**

- `requirements.txt`

**What changed:**

Added:

```text
numpy==1.26.4
soundfile==0.12.1
```

**Workflow effect:**

These packages support real RMS/energy audio validation and numerical media checks.

## Fix 8: Additional Destructive Tests Added

**Files changed:**

- `tests/test_destructive_failures.py`
- `tests/test_reliability_core.py`

**What changed:**

Added tests for:

- concat quote/path injection rejection,
- path escape rejection,
- Ollama preflight rejection when the configured model is missing.

**Workflow effect:**

The test suite now covers more of the exact bleeding vulnerabilities identified in the forensic delta.

## Verification Commands

Run these from the project root:

```bash
grep -rn "global_resource_gate" app/ --include="*.py"
grep -rn "AudioValidator\|ImageValidator\|VideoValidator" app/ --include="*.py"
grep -rn "wait_for\|timeout" app/agents app/services --include="*.py"
grep -rn "assert_ollama_ready\|ollama" app/utils/resource_gate.py app/services/local_llm.py
pytest tests/ -v
```

Expected high-level result:

- Resource gate appears in TTS, image generation, repair, Whisper, scene detection, Ollama, and FFmpeg.
- Validators appear in TTS/image/compile/orchestrator paths.
- Timeouts appear in the umbrella orchestrator and heavy agents.
- Ollama is checked at preflight and at call time.

## Remaining Local Verification

These changes are code-level hardening changes, but the following must still be verified on the target Windows computer:

- `ollama serve` is running.
- `ollama pull llama3.1:8b` or the configured model is available.
- FFmpeg is installed and on PATH.
- Whisper dependencies install correctly.
- `pytest tests/ -v` passes in the local virtual environment.
- One full job completes end-to-end.
- Resume works after interrupting a job.

