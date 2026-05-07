from __future__ import annotations

from pathlib import Path

from app.schemas.state import ValidationReport


class VideoValidator:
    """Inspect video duration, dimensions, black frames, and frozen-frame risk."""

    @staticmethod
    def validate(path: str | Path, *, generated_by: str = "ffmpeg") -> ValidationReport:
        path = Path(path)
        blocking: list[str] = []
        warnings: list[str] = []
        metadata: dict = {"path": str(path), "generated_by": generated_by}

        if not path.exists():
            return ValidationReport(valid=False, blocking_errors=["Video file does not exist."], metadata=metadata)
        size = path.stat().st_size
        metadata["bytes"] = size
        if size < 10_000:
            blocking.append(f"Video file too small ({size} bytes).")

        try:
            import cv2
            import numpy as np

            cap = cv2.VideoCapture(str(path))
            if not cap.isOpened():
                return ValidationReport(valid=False, blocking_errors=["Cannot open video file."], metadata=metadata)
            frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
            fps = float(cap.get(cv2.CAP_PROP_FPS) or 0)
            width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
            height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
            duration = frame_count / fps if fps > 0 else 0.0
            metadata.update({"frame_count": frame_count, "fps": fps, "width": width, "height": height, "duration_seconds": duration})
            if duration < 0.1:
                blocking.append("Video duration is zero or too short.")
            if width <= 0 or height <= 0:
                blocking.append("Video dimensions are invalid.")

            sample_count = min(8, max(1, frame_count))
            brightness_values = []
            diffs = []
            previous = None
            for idx in range(sample_count):
                frame_idx = int(idx * max(1, frame_count - 1) / max(1, sample_count - 1))
                cap.set(cv2.CAP_PROP_POS_FRAMES, frame_idx)
                ok, frame = cap.read()
                if not ok or frame is None:
                    continue
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                brightness_values.append(float(gray.mean()))
                if previous is not None:
                    diffs.append(float(np.mean(cv2.absdiff(previous, gray))))
                previous = gray
            cap.release()
            if brightness_values and max(brightness_values) < 5:
                blocking.append("Video appears black across sampled frames.")
            if diffs and max(diffs) < 0.3:
                warnings.append("Video may be mostly frozen/still across sampled frames.")
        except ImportError:
            warnings.append("OpenCV unavailable; only file-size validation was performed.")
        except Exception as exc:
            blocking.append(f"Video inspection failed: {exc}")

        return ValidationReport(valid=not blocking, blocking_errors=blocking, warnings=warnings, metadata=metadata)
