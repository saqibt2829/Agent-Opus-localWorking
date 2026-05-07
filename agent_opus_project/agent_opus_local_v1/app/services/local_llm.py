from __future__ import annotations

import json
from typing import Any, Type, TypeVar

from pydantic import BaseModel, ValidationError

from app.config import settings
from app.utils.resource_gate import global_resource_gate

T = TypeVar("T", bound=BaseModel)


class PromptBudgetError(ValueError):
    """Raised before local LLM calls that exceed the configured prompt budget."""


class LocalLLMClient:
    """Ollama-backed local LLM adapter with prompt budgeting and heavy-task gating."""

    def __init__(self) -> None:
        self.enabled = settings.llm_provider.lower() == "ollama" or settings.llm_mode in {"local_only", "local_first"}
        self._client = None
        if self.enabled:
            try:
                import ollama

                self._client = ollama.Client(host=settings.ollama_base_url)
            except Exception:
                self._client = None

    def _model_names(self) -> set[str]:
        if self._client is None:
            return set()
        try:
            response = self._client.list()
        except Exception:
            return set()
        models = getattr(response, "models", None)
        if models is None and isinstance(response, dict):
            models = response.get("models", [])
        names: set[str] = set()
        for model in models or []:
            if isinstance(model, dict):
                name = model.get("name") or model.get("model")
            else:
                name = getattr(model, "name", None) or getattr(model, "model", None)
            if name:
                names.add(str(name))
        return names

    def is_available(self) -> bool:
        if not self.enabled or self._client is None:
            return False
        names = self._model_names()
        configured = settings.ollama_model
        return configured in names or any(n.split(":")[0] == configured.split(":")[0] for n in names)

    def _check_available(self) -> None:
        if not self.enabled or self._client is None:
            if settings.llm_mode == "local_only":
                raise RuntimeError("Ollama is required because llm_mode=local_only, but it is unavailable.")
            raise RuntimeError("Ollama is not available. Install Ollama and run `ollama serve`.")
        if not self.is_available():
            raise RuntimeError(
                f"Ollama is reachable, but model `{settings.ollama_model}` is not available. "
                f"Run `ollama pull {settings.ollama_model}`."
            )

    @staticmethod
    def enforce_prompt_budget(prompt: str) -> None:
        if len(prompt) > settings.ollama_prompt_char_limit:
            raise PromptBudgetError(
                f"Prompt length {len(prompt)} exceeds Ollama budget {settings.ollama_prompt_char_limit}. "
                "Summarize context before calling the local model."
            )

    def generate_text(self, prompt: str, model: str | None = None) -> str:
        self._check_available()
        self.enforce_prompt_budget(prompt)

        def _call() -> str:
            response = self._client.chat(
                model=model or settings.ollama_model,
                messages=[{"role": "user", "content": prompt}],
                options={"num_ctx": max(2048, settings.ollama_prompt_char_limit // 4)},
            )
            return response.get("message", {}).get("content", "")

        return global_resource_gate.run_heavy_sync("ollama", _call)

    def _generate_json_text(self, prompt: str, schema: Type[T], model: str | None = None) -> str:
        schema_json = schema.model_json_schema()

        def _call() -> str:
            response = self._client.chat(
                model=model or settings.ollama_model,
                messages=[
                    {"role": "system", "content": "Return only valid JSON. Do not include Markdown fences."},
                    {"role": "user", "content": prompt},
                ],
                format=schema_json,
            )
            return response.get("message", {}).get("content", "{}")

        return global_resource_gate.run_heavy_sync("ollama", _call)

    def generate_json(self, prompt: str, schema: Type[T], model: str | None = None) -> T:
        """Generate strict JSON with a bounded 3-strike strategy.

        Strike 1: direct schema-constrained generation.
        Strike 2: repair the exact invalid JSON with validation errors.
        Strike 3: ask for a minimal complete JSON object for the schema. If this
        still fails, fail loudly instead of accepting poisoned partial JSON.
        """

        self._check_available()
        self.enforce_prompt_budget(prompt)

        content = self._generate_json_text(prompt, schema, model=model)
        errors: list[str] = []
        for attempt, candidate in [(1, content)]:
            try:
                return schema.model_validate_json(candidate)
            except Exception as exc:
                errors.append(f"attempt {attempt}: {exc}")

        repair_prompt = (
            "The previous JSON failed validation. Return corrected JSON only.\n"
            f"Schema name: {schema.__name__}\n"
            f"Validation errors: {errors[-1]}\n"
            f"Bad JSON: {content[:4000]}"
        )
        self.enforce_prompt_budget(repair_prompt)
        repaired = self.generate_text(repair_prompt, model=model)
        try:
            return schema.model_validate_json(repaired)
        except Exception as exc:
            errors.append(f"attempt 2: {exc}")

        minimal_prompt = (
            "Create a minimal but complete valid JSON object for this Pydantic schema. "
            "Use safe conservative defaults for missing required fields. Return JSON only.\n"
            f"Schema JSON: {json.dumps(schema.model_json_schema())[:6000]}\n"
            f"Original task prompt summary: {prompt[:2000]}\n"
            f"Previous validation errors: {' | '.join(errors)}"
        )
        self.enforce_prompt_budget(minimal_prompt)
        fallback = self.generate_text(minimal_prompt, model=model)
        try:
            return schema.model_validate_json(fallback)
        except Exception as final_error:
            raise ValueError(
                "Ollama failed to produce valid JSON after 3 bounded attempts. "
                f"Errors: {' | '.join(errors)}; final={final_error}"
            ) from final_error


class FakeLLMProvider:
    """Deterministic provider for unit tests; never calls Ollama/Gemini."""

    def __init__(self, fixtures: dict[str, Any]) -> None:
        self.fixtures = fixtures

    def is_available(self) -> bool:
        return True

    def generate_text(self, prompt: str, model: str | None = None) -> str:
        value = self.fixtures.get("text", {}).get("response", "")
        return str(value)

    def generate_json(self, prompt: str, schema: Type[T], model: str | None = None) -> T:
        data = self.fixtures.get(schema.__name__)
        if data is None:
            raise KeyError(f"No fake fixture for {schema.__name__}")
        return schema.model_validate(data)
