"""Streaming caption scaffold for live translated subtitles."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any, AsyncIterable, AsyncIterator

from dialect_engine import detect_kimeru_dialect
from intent_detector import detect_intent
from multi_engine import multi_engine_translate
from safety_filter import cultural_filter
from speech import speech_pipeline


async def _aiter_enumerate(source: AsyncIterable[bytes]) -> AsyncIterator[tuple[int, bytes]]:
    index = 0
    async for chunk in source:
        yield index, chunk
        index += 1


@dataclass(slots=True)
class CaptionFrame:
    sequence: int
    transcript: str
    translation: dict[str, Any] | None
    intent: dict[str, Any]
    dialect: str
    safety: dict[str, Any]
    transcription: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "sequence": self.sequence,
            "transcript": self.transcript,
            "translation": self.translation,
            "intent": self.intent,
            "dialect": self.dialect,
            "safety": self.safety,
            "transcription": self.transcription,
        }


class CaptionEngine:
    """Async caption pipeline that can be wired to websocket streams."""

    async def process_stream(
        self,
        audio_chunks: AsyncIterable[bytes],
        *,
        filename_prefix: str = "caption",
        provider: str | None = None,
        language: str | None = None,
        user_lang: str = "sw",
        target_lang: str | None = None,
        chat_id: str | int | None = None,
        context: dict[str, Any] | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        async for sequence, chunk in _aiter_enumerate(audio_chunks):
            filename = f"{filename_prefix}-{sequence}.wav"
            transcription = await asyncio.to_thread(
                speech_pipeline.transcribe_audio,
                chunk,
                filename=filename,
                provider=provider,
                language=language,
            )
            transcript = transcription.text.strip()
            dialect = detect_kimeru_dialect(transcript)
            intent = detect_intent(transcript)
            safety = cultural_filter(transcript)

            translation: dict[str, Any] | None = None
            if transcript:
                translation = await asyncio.to_thread(
                    multi_engine_translate,
                    transcript,
                    transcription.language or language or "auto",
                    target_lang or user_lang,
                    {
                        **(context or {}),
                        "chat_id": chat_id,
                        "conversation_id": chat_id,
                        "reference_id": filename,
                        "voice": True,
                        "realtime": True,
                    },
                )

            frame = CaptionFrame(
                sequence=sequence,
                transcript=transcript,
                translation=translation,
                intent=intent,
                dialect=dialect,
                safety=safety,
                transcription=transcription.to_dict(),
            )
            yield frame.to_dict()


caption_engine = CaptionEngine()


__all__ = ["CaptionEngine", "CaptionFrame", "caption_engine"]
