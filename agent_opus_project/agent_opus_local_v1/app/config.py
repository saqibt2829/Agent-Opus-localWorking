from __future__ import annotations

import os
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    gemini_api_key: str = ""
    google_cloud_project: str = ""
    google_application_credentials: str = ""
    output_dir: str = "./outputs"
    ffmpeg_bin: str = "ffmpeg"
    default_language_code: str = "en-US"
    default_voice_name: str = "en-US-Neural2-D"
    default_aspect_ratio: str = "9:16"
    max_script_retries: int = 3
    max_video_repair_retries: int = 3
    script_score_threshold: float = 8.0
    video_score_threshold: float = 7.0

    # Reliability/resource controls
    min_free_ram_gb: float = 6.0
    min_free_disk_gb: float = 5.0
    disk_gb_per_video_second: float = 0.05
    max_parallel_heavy_tasks: int = 1
    ffmpeg_threads: int = max(1, (os.cpu_count() or 2) // 2)
    ffmpeg_timeout_seconds: int = 600
    agent_timeout_seconds: int = 300
    tts_timeout_seconds: int = 180
    image_timeout_seconds: int = 180
    llm_timeout_seconds: int = 180
    artifact_retention_failed_days: int = 7
    artifact_retention_completed_days: int = 14
    audio_min_rms: float = 0.001
    image_min_bytes: int = 1024
    image_min_entropy: float = 0.5

    # LLM controls
    # llm_mode: local_only = no cloud fallback, local_first = allow cloud fallback, cloud_allowed = cloud OK.
    llm_mode: str = "local_first"
    llm_provider: str = "ollama"
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "llama3.1:8b"
    ollama_prompt_char_limit: int = 12000
    whisper_model: str = "base"
    enable_media_intelligence: bool = True

    # Current Google-ready defaults
    topic_model: str = "gemini-2.5-flash"
    research_model: str = "gemini-2.5-flash"
    script_model: str = "gemini-2.5-pro"
    script_score_model: str = "gemini-2.5-flash"
    image_eval_model: str = "gemini-2.5-flash"
    video_score_model: str = "gemini-2.5-flash"
    image_generation_model: str = "imagen-4.0-generate-001"

    use_google_search_grounding: bool = True
    use_model_based_scoring: bool = True
    use_imagen_generation: bool = True

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")


settings = Settings()
