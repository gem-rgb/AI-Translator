"""Speech façade for transcription, synthesis, and voice translation flows."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from router import route_bidirectional_translation
from speech_runtime import SpeechArtifact, SpeechTranscriptionResult, speech_service

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class VoicePipelineResult:
    transcription: dict[str, Any]
    translation: dict[str, Any] | None = None
    speech: dict[str, Any] | None = None
    direction: str = "incoming"
    chat_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "transcription": self.transcription,
            "translation": self.translation,
            "speech": self.speech,
            "direction": self.direction,
            "chat_id": self.chat_id,
        }


class SpeechFacade:
    """Convenience wrapper around the low-level speech runtime."""

    def transcribe_audio(
        self,
        audio_bytes: bytes,
        *,
        filename: str | None = None,
        provider: str | None = None,
        language: str | None = None,
    ) -> SpeechTranscriptionResult:
        return speech_service.transcribe_audio(
            audio_bytes,
            filename=filename,
            provider=provider,
            language=language,
        )

    def speak_text(
        self,
        text: str,
        *,
        provider: str | None = None,
        target_lang: str | None = None,
        voice: str | None = None,
        style: str | None = None,
        domain: str | None = None,
    ) -> SpeechArtifact:
        return speech_service.speak_text(
            text,
            provider=provider,
            target_lang=target_lang,
            voice=voice,
            style=style,
            domain=domain,
        )

    def process_voice(
        self,
        audio_bytes: bytes,
        *,
        filename: str | None = None,
        provider: str | None = None,
        language: str | None = None,
        user_lang: str,
        chat_id: str | int | None = None,
        direction: str = "incoming",
        target_lang: str | None = None,
        translate: bool = True,
        speak: bool = False,
        translation_context: dict[str, Any] | None = None,
        tts_provider: str | None = None,
        tts_voice: str | None = None,
    ) -> VoicePipelineResult:
        transcription = self.transcribe_audio(
            audio_bytes,
            filename=filename,
            provider=provider,
            language=language,
        )
        translation: dict[str, Any] | None = None
        speech: dict[str, Any] | None = None

        if translate and transcription.text.strip():
            translation = route_bidirectional_translation(
                transcription.text,
                user_lang=user_lang,
                chat_id=chat_id,
                direction=direction,
                source_lang=transcription.language or "auto",
                target_lang=target_lang,
                context={
                    **(translation_context or {}),
                    "voice": True,
                    "realtime": direction == "incoming",
                    "reference_id": filename,
                },
            )

        if speak:
            spoken_text = (translation or {}).get("translated_text") or (translation or {}).get("translated") or transcription.text
            artifact = self.speak_text(
                spoken_text,
                provider=tts_provider,
                target_lang=target_lang or user_lang,
                voice=tts_voice,
            )
            speech = artifact.to_dict()

        return VoicePipelineResult(
            transcription=transcription.to_dict(),
            translation=translation,
            speech=speech,
            direction=direction,
            chat_id=str(chat_id) if chat_id is not None else None,
        )


speech_pipeline = SpeechFacade()

