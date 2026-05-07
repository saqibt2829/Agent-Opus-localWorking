from __future__ import annotations

import json
from typing import Optional, Type

from google import genai
from google.genai import types
from pydantic import BaseModel

from app.config import settings


class GeminiClient:
    def __init__(self) -> None:
        self.enabled = bool(settings.gemini_api_key)
        self.client = genai.Client(api_key=settings.gemini_api_key) if self.enabled else None

    def is_available(self) -> bool:
        if settings.llm_mode == "local_only":
            return False
        return self.enabled and self.client is not None

    def generate_json(
        self,
        model: str,
        prompt: str,
        schema: Type[BaseModel],
        use_google_search: bool = False,
    ) -> BaseModel:
        if not self.is_available():
            raise RuntimeError("Gemini API key is not configured.")

        config_kwargs: dict = {
            "response_mime_type": "application/json",
            "response_schema": schema,
        }
        if use_google_search and settings.use_google_search_grounding:
            grounding_tool = types.Tool(google_search=types.GoogleSearch())
            config_kwargs["tools"] = [grounding_tool]

        response = self.client.models.generate_content(
            model=model,
            contents=prompt,
            config=types.GenerateContentConfig(**config_kwargs),
        )

        parsed = getattr(response, "parsed", None)
        if parsed is not None:
            if isinstance(parsed, schema):
                return parsed
            return schema.model_validate(parsed)

        text = getattr(response, "text", None)
        if not text:
            raise ValueError("Gemini returned no text for JSON response.")
        data = json.loads(text)
        return schema.model_validate(data)

    def generate_text(self, model: str, prompt: str, use_google_search: bool = False) -> str:
        if not self.is_available():
            raise RuntimeError("Gemini API key is not configured.")

        config: Optional[types.GenerateContentConfig] = None
        if use_google_search and settings.use_google_search_grounding:
            config = types.GenerateContentConfig(
                tools=[types.Tool(google_search=types.GoogleSearch())]
            )
        response = self.client.models.generate_content(model=model, contents=prompt, config=config)
        return response.text or ""
