from __future__ import annotations

import math
from pathlib import Path

from PIL import Image

from app.config import settings
from app.schemas.state import ValidationReport


class ImageValidator:
    """Inspect image bytes, dimensions, entropy, and provenance."""

    @staticmethod
    def validate(path: str | Path, *, generated_by: str = "unknown") -> ValidationReport:
        path = Path(path)
        blocking: list[str] = []
        warnings: list[str] = []
        metadata: dict = {"path": str(path), "generated_by": generated_by}

        if not path.exists():
            return ValidationReport(valid=False, blocking_errors=["Image file does not exist."], metadata=metadata)
        size = path.stat().st_size
        metadata["bytes"] = size
        if size < settings.image_min_bytes:
            blocking.append(f"Image file too small ({size} bytes).")
        if generated_by == "placeholder" or generated_by.startswith("fallback"):
            blocking.append(f"Image provenance is not publishable: {generated_by}.")

        try:
            with Image.open(path) as img:
                width, height = img.size
                metadata.update({"width": width, "height": height, "format": img.format or "unknown"})
                if width < 100 or height < 100:
                    blocking.append(f"Image dimensions too small: {width}x{height}.")
                entropy = ImageValidator._entropy(img.convert("L"))
                metadata["entropy"] = entropy
                if entropy < settings.image_min_entropy:
                    warnings.append(f"Image entropy is low ({entropy:.2f}); may be blank/placeholder-like.")
        except Exception as exc:
            blocking.append(f"Image unreadable: {exc}")

        return ValidationReport(valid=not blocking, blocking_errors=blocking, warnings=warnings, metadata=metadata)

    @staticmethod
    def _entropy(img: Image.Image) -> float:
        hist = img.histogram()
        total = sum(hist) or 1
        entropy = 0.0
        for count in hist:
            if count:
                p = count / total
                entropy -= p * math.log2(p)
        return entropy
