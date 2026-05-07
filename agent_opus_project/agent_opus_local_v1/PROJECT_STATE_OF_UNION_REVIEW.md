# Agent Opus Local — Full Project Review and Focus Guide

**Project:** Agent Opus Local  
**Package reviewed:** `agent_opus_local_v1_final_mile_9_ready.zip`  
**Review purpose:** Give a single, fresh reference document explaining where the project stands, what changed, how the workflow works, what is strong, what remains risky, and where to focus next.

---

## 1. Executive Summary

Agent Opus Local has evolved from a general AI-agent prototype into a local-first video-processing orchestration system. The current project is no longer only a concept or whitepaper. It now contains a structured FastAPI application, specialized agents, local LLM routing, hardware preflight checks, job locking, atomic checkpointing, artifact manifests, media validation, FFmpeg safety wrappers, resource gating, repair bounds, and a small reliability test suite.

The project’s biggest achievement is not yet “perfect video generation.” The biggest achievement is that the system now has the architecture needed to survive local-machine failures. It has moved from a fragile happy-path pipeline toward a system that can fail early, fail loudly, and protect the user’s computer from runaway processes.

Current practical score estimate:

| Area | Current Status | Estimated Score |
|---|---:|---:|
| Architecture design | Strong | 9/10 |
| Reliability structure | Strong but still needs runtime proof | 8/10 |
| Local-first enforcement | Mostly implemented | 8/10 |
| Test proof | Started but not enough | 4/10 |
| End-to-end MVP readiness | Partially ready | 6.5–7/10 |
| Overall project state | Serious prototype, not final product | ~70% MVP-ready |

The next best move is not more feature design. The next best move is to focus on **local execution readiness**: environment setup, dependency stability, one clean 10-second job, and fixing the first real runtime failure.

---

## 2. Current Architecture Recap

### 2.1 High-Level Workflow

The current intended workflow is:

```text
User request
→ FastAPI /jobs endpoint
→ hardware preflight
→ Ollama preflight
→ job_id validation
→ per-job file lock
→ checkpoint create/load
→ topic agent
→ research agent
→ script agent
→ script scoring
→ TTS/audio generation
→ audio validation
→ image generation
→ image validation
→ FFmpeg compilation
→ video validation
→ video scoring
→ bounded repair if needed
→ final result.json + checkpoint + artifact manifest
```

### 2.2 Main Components

#### `app/main.py`
The FastAPI entry point. It receives job requests, translates reliability exceptions into HTTP responses, and delegates real work to the orchestrator.

#### `app/agents/umbrella.py`
The main orchestrator. It coordinates all stage agents, manages preflight, locks, checkpointing, validation, timeouts, repair logic, and result writing.

#### `app/agents/*`
Specialized agents:

- `topic_agent.py` — topic selection
- `research_agent.py` — research pack generation
- `script_agent.py` — script generation
- `script_score_agent.py` — script quality scoring
- `tts_agent.py` — audio narration generation
- `image_agent.py` — visual/image generation
- `video_compile_agent.py` — video compilation stage wrapper
- `video_score_agent.py` — final video score
- `repair_agent.py` — repairs weak scenes/assets

#### `app/services/local_llm.py`
Local Ollama-based LLM client with prompt budgeting, JSON generation controls, and resource-gated inference.

#### `app/services/llm_router.py`
Routes model calls according to local-first/local-only behavior.

#### `app/utils/resource_gate.py`
Protects the local machine with RAM/disk preflight and heavy-process gating.

#### `app/services/checkpointer.py`
Handles checkpoint creation, atomic writes, backup recovery, artifact manifests, validation/quarantine, and state persistence.

#### `app/utils/ffmpeg.py`
Runs FFmpeg using a hardened subprocess wrapper, safe concat validation, stderr logging, timeout handling, and process-group kill behavior.

#### `app/services/validators/*`
Checks media artifacts beyond simple file existence:

- audio duration and RMS/energy
- image dimensions, entropy, and placeholder provenance
- video duration, frame sampling, black/frozen frame risk

#### `tests/*`
Contains reliability tests for locks, checkpoint recovery, FFmpeg failure behavior, preflight rejection, repair timeout, and destructive cases.

---

## 3. Major Changelog From Day 1 to Now

### 3.1 General Agent Prototype

Initial project direction:

- Simple LLM tool-calling agent
- Tool registry
- Memory/state concept
- Basic CLI-style operation
- General tools like calculator, weather, search, memory, task manager

Result: a good learning foundation, but not specialized enough for video automation.

### 3.2 Opus-Style Video Orchestrator

The project then shifted toward an Opus-like video workflow:

- topic selection
- research generation
- script generation
- script scoring
- TTS/audio generation
- image generation
- FFmpeg compilation
- video scoring
- repair logic
- job IDs
- result persistence

Result: the project became a video pipeline rather than a chatbot.

### 3.3 Forensic Reliability Phase

The red-team review identified critical operational failures:

- Ollama existed but was not truly primary
- Checkpoints were not safely atomic
- FFmpeg could hang or leave zombie processes
- Silent audio and placeholder images could pass validation
- Repair loops could run too long or without improvement
- Tests were missing
- Resource contention could crash a local machine
- Path traversal and concurrent job risks existed

Result: project focus changed from adding features to hardening failure paths.

### 3.4 Hardened Reliability Pass

Major reliability additions:

- `LocalResourceGate`
- hardware RAM/disk preflight
- Ollama server/model preflight
- per-job file locks
- atomic checkpoint writes
- backup checkpoint recovery
- artifact manifests with SHA-256 and provenance
- rejected artifact quarantine
- strict/safe FFmpeg wrapper
- safe concat path validation
- stderr logging
- agent timeouts
- prompt budgeting
- audio/image/video validators
- bounded video repair
- final-mile repair timeout
- initial destructive/reliability tests

Result: the codebase is now a serious reliability-first local prototype.

---

## 4. What Changed in the Latest Final-Mile Package

The latest package includes final-mile work intended to move the system closer to the 9.0/10 target.

### 4.1 Repair Attempt Timeout

**File:** `app/agents/umbrella.py`

The video repair loop was already bounded by maximum retries, but each repair attempt could still hang. The final-mile update wraps the repair call with a timeout:

```python
assets = await asyncio.wait_for(
    self.repair_agent.run(
        script,
        assets,
        video_score.weak_scene_numbers,
        str(job_dir),
    ),
    timeout=settings.image_timeout_seconds,
)
```

Why it matters:

- prevents one stuck repair from freezing the entire pipeline
- records timeout state in the checkpoint
- stops repair safely instead of hanging forever
- improves mission-readiness of long-running local jobs

### 4.2 New Final-Mile Tests

**File:** `tests/test_final_mile_repair_and_preflight.py`

Added tests for:

1. repair attempt timeout returns original assets safely
2. repair timeout does not compile/rescore stale assets
3. repair stops after no monotonic improvement
4. low RAM preflight rejection
5. low disk preflight rejection before Ollama is touched

Why it matters:

- protects against runaway repair stages
- proves low-resource rejection logic works
- prevents wasting time when the machine cannot run the job
- starts closing the testing gap

### 4.3 Low-RAM and Low-Disk Preflight Focus

The project now prioritizes rejecting impossible jobs before work starts.

Example expected behavior:

```text
MIN_FREE_RAM_GB=999
POST /jobs
→ immediate HTTP 422
→ no job work begins
```

Why it matters:

- local AI media processing can crash weak machines
- preflight failures are safer than mid-job failures
- it protects your laptop and prevents corrupted half-jobs

---

## 5. Current Strengths

### 5.1 Architecture Is Modular

Agents, services, validators, schemas, and utilities are separated. This makes the project maintainable and easier to debug.

### 5.2 Reliability Is Now Part of the Design

The project now has:

- preflight checks
- job locks
- resource gating
- atomic checkpoints
- backup recovery
- artifact manifests
- validation reports
- quarantine behavior
- timeout wrappers
- bounded repair

### 5.3 It Fails More Honestly

The old version could produce fake success. The current version should reject broken artifacts such as silent audio, placeholder images, and bad videos.

This is important because a video pipeline should not report success if the final output is unusable.

### 5.4 Local-First Is Much More Real

Ollama server/model checks now happen early. This avoids wasting multiple stages of work before discovering that the local model is not available.

### 5.5 The Test Suite Exists Now

The project no longer has zero tests. It includes tests for high-risk failure paths such as checkpoint backup recovery, path traversal, FFmpeg timeout, resource preflight, and repair timeout.

---

## 6. Current Weaknesses and Risks

### 6.1 End-to-End Execution Is Not Yet Proven

The biggest missing proof is a successful local run:

```text
POST /jobs
→ 10-second job
→ final video or clean expected failure
```

Until this happens, the project is still a hardened prototype rather than a confirmed MVP.

### 6.2 Windows Dependency Risk Is High

Most likely first-run failures:

- FFmpeg not installed or not in PATH
- Ollama not running
- model not pulled
- `soundfile`/libsndfile issue
- Whisper install issue
- OpenCV import issue
- PowerShell path issues

### 6.3 Test Coverage Is Still Too Low

The current tests are meaningful, but still not enough for mission-ready confidence. The project likely has roughly 14 reliability tests after the final-mile patch, but should eventually have 40+.

### 6.4 Real Media Quality Is Still Not the Main Strength

The architecture can orchestrate media work, but the actual creative quality depends on:

- TTS provider quality
- image generation quality
- local model quality
- script prompt quality
- scoring quality

These should come after runtime stability.

### 6.5 Local Hardware Limits Remain Real

Even with good gating, local AI media pipelines can be slow. Ollama, Whisper, and FFmpeg are heavy. The system is designed to avoid crashes, not to magically make weak hardware fast.

---

## 7. Performance Audit

### 7.1 Estimated Completion

| Dimension | Estimate |
|---|---:|
| Architecture | 85–90% |
| Reliability infrastructure | 75–80% |
| Local-first behavior | 75–85% |
| End-to-end product functionality | 60–70% |
| Test confidence | 30–40% |
| MVP readiness | ~70% |

### 7.2 Bottlenecks

#### Bottleneck 1: Environment setup
The largest immediate bottleneck is likely installing and configuring all local dependencies on Windows.

#### Bottleneck 2: Native media libraries
FFmpeg, Whisper, OpenCV, and soundfile can fail for reasons unrelated to project logic.

#### Bottleneck 3: Local model quality
Ollama may produce malformed JSON, weak scripts, or slow responses. Prompt budgeting and JSON repair help, but local LLM quality is still a constraint.

#### Bottleneck 4: Testing gap
More tests are required before trusting the system unsupervised.

### 7.3 Wins

- The pipeline is no longer happy-path only.
- It has real state recovery design.
- It has stronger media validation.
- It has safer FFmpeg execution.
- It now protects the machine before starting impossible jobs.

---

## 8. Friction Analysis

### 8.1 Where the Project Struggled Most

The biggest struggle was not writing new features. It was turning architectural promises into enforced runtime behavior.

Repeated friction areas:

- local-first claim vs. actual Gemini dependency
- documentation claims vs. code enforcement
- checkpoint concept vs. atomic checkpoint implementation
- FFmpeg wrapper concept vs. zombie-process prevention
- validator existence vs. validator enforcement
- repair loop concept vs. bounded/time-limited repair
- reliability claims vs. test proof

### 8.2 Main Blind Spot

The main blind spot has been treating design maturity as proof of runtime reliability.

A system can have:

- great architecture
- strong documentation
- impressive diagrams
- good file structure

and still fail immediately on a real Windows machine if FFmpeg, Ollama, Whisper, or soundfile are not configured correctly.

### 8.3 What This Means Going Forward

Do not add more features until the current system can run locally.

The next stage should be:

```text
install → run tests → start API → submit job → inspect outputs → fix first failure
```

---

## 9. Where to Focus Instead of Testing

Testing is important, but you asked where to focus **instead of testing**. The answer is: focus on **runtime readiness and environment proof**.

### 9.1 Priority 1: Make the project run on your machine

This is more important than adding more code.

Focus checklist:

```text
Python version works
virtual environment works
requirements install
Ollama runs
model is pulled
FFmpeg works in terminal
Whisper imports
soundfile imports
OpenCV imports
FastAPI starts
```

### 9.2 Priority 2: Run the smallest possible job

Do not start with a large video.

Use:

```text
duration_seconds = 10
WHISPER_MODEL = tiny
OLLAMA_MODEL = llama3.1:8b or llama3.2:3b
```

The goal is not quality. The goal is to see the pipeline execute.

### 9.3 Priority 3: Study the output folder

After a job attempt, inspect:

```text
outputs/<job_id>/checkpoint.json
outputs/<job_id>/checkpoint.prev.json
outputs/<job_id>/artifacts.json
outputs/<job_id>/logs/
outputs/<job_id>/rejected_artifacts/
outputs/<job_id>/result.json
```

This will teach you how the system behaves better than any whitepaper.

### 9.4 Priority 4: Fix environment failures one by one

Most first failures will be local setup problems.

Expected failure order:

1. Ollama not reachable
2. model not pulled
3. FFmpeg not found
4. missing native Python package
5. TTS/image provider not configured
6. validator rejects fallback media

Do not panic if the first job fails. A clean failure is useful.

### 9.5 Priority 5: Learn the code paths

Instead of adding features, read these files deeply:

```text
app/main.py
app/agents/umbrella.py
app/config.py
app/utils/resource_gate.py
app/services/checkpointer.py
app/utils/ffmpeg.py
app/services/validators/audio.py
app/services/validators/image.py
app/services/validators/video.py
```

If you understand these files, you understand the project.

---

## 10. Immediate Execution Plan

### Step 1: Install requirements

```powershell
python -m venv venv
.\venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### Step 2: Verify tools

```powershell
ollama list
ffmpeg -version
python -c "import whisper, cv2, soundfile; print('media deps ok')"
```

### Step 3: Configure `.env`

```env
LLM_MODE=local_only
LLM_PROVIDER=ollama
OLLAMA_BASE_URL=http://127.0.0.1:11434
OLLAMA_MODEL=llama3.1:8b
WHISPER_MODEL=tiny
MIN_FREE_RAM_GB=6
MIN_FREE_DISK_GB=5
OUTPUT_DIR=outputs
```

### Step 4: Run preflight manually

```powershell
python -c "from app.utils.resource_gate import assert_ollama_ready; assert_ollama_ready(); print('ollama ok')"
python -c "from app.utils.resource_gate import run_hardware_preflight; run_hardware_preflight(10, 'outputs'); print('hardware ok')"
```

### Step 5: Start API

```powershell
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

### Step 6: Submit smallest job

```powershell
curl.exe -X POST "http://127.0.0.1:8000/jobs" ^
  -H "Content-Type: application/json" ^
  -d "{\"niche\":\"AI study tips\",\"duration_seconds\":10}"
```

PowerShell alternative:

```powershell
curl.exe -X POST "http://127.0.0.1:8000/jobs" `
  -H "Content-Type: application/json" `
  -d "{\"niche\":\"AI study tips\",\"duration_seconds\":10}"
```

---

## 11. Definition of Done for Final MVP

The MVP is done when:

```text
1. Fresh zip extracts cleanly.
2. requirements.txt installs in a new venv.
3. Ollama preflight passes.
4. Hardware preflight passes.
5. FFmpeg is detected.
6. Whisper imports.
7. FastAPI starts.
8. A 10-second job creates an output job folder.
9. checkpoint.json exists.
10. checkpoint.prev.json exists.
11. artifacts.json exists.
12. logs/ exists.
13. bad artifacts are rejected or quarantined.
14. final video is created OR the failure is clear and correct.
15. one resume scenario is tested.
```

The final MVP does not need perfect video quality. It needs reliable, inspectable behavior.

---

## 12. Final Recommendation

Your next focus should be:

```text
Execution > New Features
Environment > More Documents
One Real Job > More Architecture
Logs > Assumptions
Small Video > Big Video
```

Do not work on UI, dashboards, batch mode, music, subtitles, or fancy prompts yet.

Focus on this:

```text
Can I run one 10-second job on my own computer without fake success?
```

If yes, the project becomes a real MVP candidate.

If no, the first failure tells us exactly what to fix next.

---

## 13. Quick Status Sentence

Agent Opus Local is currently a hardened, local-first video automation prototype with strong reliability architecture and partial test proof. It is ready for local execution trials, but not yet ready for unsupervised production use until one full job and one resume path are verified on the target Windows machine.
