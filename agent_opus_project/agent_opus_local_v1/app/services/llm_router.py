from __future__ import annotations

from typing import Type, TypeVar

from pydantic import BaseModel

from app.config import settings
from app.services.gemini_client import GeminiClient
from app.services.local_llm import LocalLLMClient

T = TypeVar("T", bound=BaseModel)


class LLMRouter:
    """Capability-light provider router with explicit local_only semantics."""

    def __init__(self) -> None:
        self.local = LocalLLMClient()
        self.gemini = GeminiClient()

    def generate_json(self, *, prompt: str, schema: Type[T], gemini_model: str, use_google_search: bool = False) -> T:
        if settings.llm_provider.lower() == "ollama" or settings.llm_mode in {"local_only", "local_first"}:
            if self.local.is_available():
                return self.local.generate_json(prompt, schema)
            if settings.llm_mode == "local_only":
                raise RuntimeError("Local LLM required but Ollama is unavailable.")

        if self.gemini.is_available():
            return self.gemini.generate_json(
                model=gemini_model,
                prompt=prompt,
                schema=schema,
                use_google_search=use_google_search,
            )

        raise RuntimeError("No LLM provider available for JSON generation.")
