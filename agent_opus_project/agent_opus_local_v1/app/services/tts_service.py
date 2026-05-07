from __future__ import annotations

from pathlib import Path
from typing import Optional, Tuple

from app.config import settings
from app.utils.ffmpeg import run_ffmpeg
from app.utils.security import escape_ssml_text


class TTSService:
    """Text-to-speech service with explicit provenance for every artifact."""

    def __init__(self) -> None:
        self.client = None
        if settings.google_application_credentials or settings.google_cloud_project:
            try:
                from google.cloud import texttospeech

                self.texttospeech = texttospeech
                self.client = texttospeech.TextToSpeechClient()
            except Exception:
                self.client = None

    @staticmethod
    def apply_ssml_pauses(text: str) -> str:
        """HTML-escape narration before adding SSML pauses."""

        safe = escape_ssml_text(text)
        safe = safe.replace(". ", '. <break time="300ms"/> ')
        safe = safe.replace(", ", ', <break time="120ms"/> ')
        return f"<speak>{safe}</speak>"

    def synthesize(self, text: str, output_path: str, language_code: Optional[str] = None) -> Tuple[str, str]:
        """Create narration audio and return (path, provenance)."""

        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)

        if self.client is not None:
            synthesis_input = self.texttospeech.SynthesisInput(ssml=self.apply_ssml_pauses(text))
            voice = self.texttospeech.VoiceSelectionParams(
                language_code=language_code or settings.default_language_code,
                name=settings.default_voice_name,
            )
            audio_config = self.texttospeech.AudioConfig(
                audio_encoding=self.texttospeech.AudioEncoding.MP3
            )
            response = self.client.synthesize_speech(
                input=synthesis_input,
                voice=voice,
                audio_config=audio_config,
            )
            out.write_bytes(response.audio_content)
            return str(out), "google_tts"

        # Fallback is explicitly marked. Validators reject this for publishable output.
        duration = max(2.0, min(20.0, len(text.split()) / 2.5))
        cmd = [
            settings.ffmpeg_bin,
            "-y",
            "-threads",
            str(settings.ffmpeg_threads),
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=44100:cl=mono",
            "-t",
            str(round(duration, 2)),
            "-q:a",
            "9",
            "-acodec",
            "libmp3lame",
            str(out),
        ]
        try:
            run_ffmpeg(cmd, job_dir=out.parent, label=f"tts_fallback_{out.stem}", timeout=60)
        except Exception:
            out.write_bytes(b"")
        return str(out), "fallback_silence"
