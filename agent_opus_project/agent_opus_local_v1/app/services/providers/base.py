from __future__ import annotations

from typing import Protocol, Type, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class LLMProvider(Protocol):
    def is_available(self) -> bool: ...
    def generate_text(self, prompt: str, model: str | None = None) -> str: ...
    def generate_json(self, prompt: str, schema: Type[T], model: str | None = None) -> T: ...
