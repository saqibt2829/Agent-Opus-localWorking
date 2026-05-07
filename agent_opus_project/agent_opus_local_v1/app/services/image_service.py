from __future__ import annotations

from pathlib import Path
from typing import Tuple

from PIL import Image, ImageDraw
from pydantic import BaseModel, ConfigDict, confloat

from app.config import settings
from app.services.gemini_client import GeminiClient


class ImageEval(BaseModel):
    model_config = ConfigDict(strict=True)
    score: confloat(ge=0.0, le=10.0)
    reasons: list[str]


class ImageService:
    """Generate images with explicit provenance; placeholders are never hidden."""

    def __init__(self) -> None:
        self.gemini = GeminiClient()

    def generate_image(self, prompt: str, output_path: str) -> Tuple[str, str]:
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)

        if self.gemini.is_available() and settings.use_imagen_generation and settings.llm_mode != "local_only":
            try:
                response = self.gemini.client.models.generate_images(
                    model=settings.image_generation_model,
                    prompt=prompt,
                )
                generated_images = getattr(response, "generated_images", None) or []
                if generated_images:
                    image_obj = generated_images[0].image
                    image_obj.save(out)
                    return str(out), "imagen"
            except Exception:
                pass

        img = Image.new("RGB", (720, 1280), color=(22, 22, 30))
        draw = ImageDraw.Draw(img)
        text = prompt[:300]
        draw.multiline_text((40, 60), text, spacing=8)
        img.save(out, "PNG")
        return str(out), "placeholder"

    def score_alignment(self, narration: str, visual_description: str, image_path: str) -> float:
        if self.gemini.is_available() and settings.use_model_based_scoring and settings.llm_mode != "local_only":
            prompt = f"""
Score how well this image would align with the scene description and narration.
Return JSON with:
- score (0-10)
- reasons

Narration:
{narration}

Expected visual:
{visual_description}

Image path available to the application: {image_path}
If you cannot inspect the image bytes in this environment, infer conservatively from the prompt-fit context.
"""
            try:
                result = self.gemini.generate_json(
                    model=settings.image_eval_model,
                    prompt=prompt,
                    schema=ImageEval,
                )
                return float(result.score)
            except Exception:
                pass

        overlap = len(set(narration.lower().split()) & set(visual_description.lower().split()))
        return min(10.0, 5.0 + overlap * 0.2)

    def score_quality(self, image_path: str) -> float:
        try:
            with Image.open(image_path) as img:
                width, height = img.size
            if width >= 720 and height >= 1280:
                return 8.5
            if width >= 512 and height >= 512:
                return 7.3
            return 6.4
        except Exception:
            return 0.0
