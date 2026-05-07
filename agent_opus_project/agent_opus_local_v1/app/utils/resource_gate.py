from __future__ import annotations

import asyncio
import os
import shutil
import threading
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

try:
    import psutil
except Exception:  # pragma: no cover - optional dependency fallback
    psutil = None

from app.config import settings


@dataclass(frozen=True)
class ResourceBudget:
    """Snapshot of the local machine resources used to accept/reject jobs."""

    free_ram_gb: float
    free_disk_gb: float
    cpu_count: int
    ollama_checked: bool = False
    ollama_model_available: bool = False


class HardwarePreflightError(RuntimeError):
    """Raised when the local machine cannot safely start a heavy video job."""


class LocalResourceGate:
    """Global gate for heavy local processes.

    Ollama inference, Whisper transcription, image generation/TTS fallback, and
    FFmpeg encoding are heavy CPU/RAM/VRAM consumers. The pipeline is
    intentionally conservative: only one heavy task is allowed at a time unless
    settings are changed later.
    """

    def __init__(self, max_parallel_heavy_tasks: int = 1) -> None:
        self._async_sem = asyncio.Semaphore(max_parallel_heavy_tasks)
        self._sync_lock = threading.RLock()

    @asynccontextmanager
    async def heavy(self, label: str):
        await self._async_sem.acquire()
        try:
            yield
        finally:
            self._async_sem.release()

    @contextmanager
    def heavy_sync(self, label: str):
        with self._sync_lock:
            yield

    async def run_heavy(self, label: str, coro):
        async with self.heavy(label):
            return await coro

    def run_heavy_sync(self, label: str, fn, *args, **kwargs):
        with self.heavy_sync(label):
            return fn(*args, **kwargs)


global_resource_gate = LocalResourceGate(settings.max_parallel_heavy_tasks)


def get_resource_budget(output_dir: str | Path | None = None) -> ResourceBudget:
    """Return current RAM/disk budget with a psutil fallback."""

    if psutil is not None:
        free_ram_gb = psutil.virtual_memory().available / (1024 ** 3)
    else:
        # Conservative fallback cannot know memory; allow setup but make this obvious.
        free_ram_gb = 999.0

    target = Path(output_dir or settings.output_dir)
    target.mkdir(parents=True, exist_ok=True)
    disk = shutil.disk_usage(target)
    free_disk_gb = disk.free / (1024 ** 3)
    return ResourceBudget(
        free_ram_gb=round(free_ram_gb, 2),
        free_disk_gb=round(free_disk_gb, 2),
        cpu_count=os.cpu_count() or 1,
    )


def required_disk_gb_for_duration(duration_seconds: int) -> float:
    """Estimate conservative temporary-media disk budget for one local job."""

    return max(settings.min_free_disk_gb, duration_seconds * settings.disk_gb_per_video_second)


def _ollama_model_names(response: Any) -> set[str]:
    """Normalize multiple ollama-python response shapes into model names."""

    models = getattr(response, "models", None)
    if models is None and isinstance(response, dict):
        models = response.get("models", [])
    names: set[str] = set()
    for model in models or []:
        name = None
        if isinstance(model, dict):
            name = model.get("name") or model.get("model")
        else:
            name = getattr(model, "name", None) or getattr(model, "model", None)
        if name:
            names.add(str(name))
    return names


def assert_ollama_ready() -> None:
    """Fail early if local-first/local-only mode cannot actually use Ollama.

    The previous implementation checked Ollama only at first LLM call. That can
    waste earlier pipeline stages. This preflight check verifies both the server
    and configured model before accepting a job.
    """

    if settings.llm_mode not in {"local_only", "local_first"} and settings.llm_provider.lower() != "ollama":
        return
    try:
        import ollama

        client = ollama.Client(host=settings.ollama_base_url)
        response = client.list()
        names = _ollama_model_names(response)
    except Exception as exc:
        if settings.llm_mode == "local_only" or settings.llm_provider.lower() == "ollama":
            raise HardwarePreflightError(
                f"Ollama is required but not reachable at {settings.ollama_base_url}. "
                "Start Ollama with `ollama serve`."
            ) from exc
        return

    configured = settings.ollama_model
    # Accept exact name or tag-compatible prefix, e.g. llama3.1:8b vs llama3.1.
    if configured not in names and not any(n.split(":")[0] == configured.split(":")[0] for n in names):
        if settings.llm_mode == "local_only" or settings.llm_provider.lower() == "ollama":
            raise HardwarePreflightError(
                f"Ollama is running but model `{configured}` is not pulled. "
                f"Available models: {sorted(names) or 'none'}. Run `ollama pull {configured}`."
            )


def run_hardware_preflight(duration_seconds: int, output_dir: str | Path | None = None) -> ResourceBudget:
    """Reject jobs that are likely to OOM, fill disk, or miss local LLM before start."""

    budget = get_resource_budget(output_dir)
    required_disk = required_disk_gb_for_duration(duration_seconds)

    if budget.free_ram_gb < settings.min_free_ram_gb:
        raise HardwarePreflightError(
            f"Insufficient RAM for local pipeline: {budget.free_ram_gb:.2f} GB available; "
            f"requires at least {settings.min_free_ram_gb:.2f} GB."
        )

    if budget.free_disk_gb < required_disk:
        raise HardwarePreflightError(
            f"Insufficient disk for local media artifacts: {budget.free_disk_gb:.2f} GB available; "
            f"requires at least {required_disk:.2f} GB."
        )

    assert_ollama_ready()
    return ResourceBudget(
        free_ram_gb=budget.free_ram_gb,
        free_disk_gb=budget.free_disk_gb,
        cpu_count=budget.cpu_count,
        ollama_checked=True,
        ollama_model_available=True,
    )
