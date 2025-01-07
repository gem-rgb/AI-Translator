"""Bidirectional translation API router."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
from typing import Any

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field

from caption_engine import caption_engine
from context_manager import chat_context_manager
from detector import detect_language_intent
from multi_engine import multi_engine_translate
from router import route_bidirectional_translation
from speech import speech_pipeline
from telegram_client import bidirectional_telegram_client

logger = logging.getLogger(__name__)

router = APIRouter()


class DetectRequest(BaseModel):
    text: str = Field(..., min_length=1)
    user_lang: str = Field("en", min_length=1)
    direction: str = Field("incoming", pattern="^(incoming|outgoing)$")


class BidirectionalTranslateRequest(BaseModel):
    text: str | None = None
    chat_id: str | None = None
    user_lang: str = Field("en", min_length=1)
    direction: str = Field("incoming", pattern="^(incoming|outgoing)$")
    source_lang: str = Field("auto", min_length=1)
    target_lang: str | None = None
    provider: str | None = None
    style: str | None = None
    domain: str | None = None
    realtime: bool = False
    use_memory: bool = True
    quality_gate: bool = False
    send: bool = False
    voice: bool = False
    audio_base64: str | None = None
    filename: str | None = None
    speech_stt_provider: str | None = None
    speech_tts_provider: str | None = None
    tts_voice: str | None = None
    translation_mode: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class ChatModeRequest(BaseModel):
    mode: str = Field("auto", pattern="^(auto|manual|always)$")


class ChatLanguageRequest(BaseModel):
    language: str = Field(..., min_length=1)


class ConsensusTranslateRequest(BaseModel):
    text: str = Field(..., min_length=1)
    chat_id: str | None = None
    user_lang: str = Field("sw", min_length=1)
    source_lang: str = Field("auto", min_length=1)
    target_lang: str | None = None
    provider: str | None = None
    style: str | None = None
    domain: str | None = None
    preferred_providers: list[str] = Field(default_factory=list)
    offline: bool = False
    use_memory: bool = True
    quality_gate: bool = False
    metadata: dict[str, Any] = Field(default_factory=dict)


class CaptionStreamRequest(BaseModel):
    text: str | None = None
    audio_base64: str | None = None
    filename: str | None = None
    provider: str | None = None
    language: str | None = None
    user_lang: str = Field("sw", min_length=1)
    target_lang: str | None = None
    chat_id: str | None = None
    style: str | None = None
    domain: str | None = None
    translation_mode: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


def _decode_audio(audio_base64: str) -> bytes:
    try:
        return base64.b64decode(audio_base64, validate=True)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid audio payload: {exc}") from exc


async def _single_chunk_stream(audio_bytes: bytes):
    yield audio_bytes


@router.post("/api/detect")
async def api_detect(payload: DetectRequest):
    return detect_language_intent(payload.text, user_lang=payload.user_lang, direction=payload.direction)


@router.post("/api/translate/bidirectional")
async def api_translate_bidirectional(payload: BidirectionalTranslateRequest):
    context = {
        "provider": payload.provider,
        "style": payload.style,
        "domain": payload.domain,
        "realtime": payload.realtime,
        "use_memory": payload.use_memory,
        "quality_gate": payload.quality_gate,
        "translation_mode": payload.translation_mode,
        "metadata": payload.metadata,
        "voice": payload.voice,
    }

    if payload.audio_base64:
        if payload.send and payload.chat_id is not None and payload.direction == "outgoing":
            return await bidirectional_telegram_client.send_translated_voice(
                payload.chat_id,
                _decode_audio(payload.audio_base64),
                filename=payload.filename,
                provider=payload.speech_stt_provider,
                language=payload.source_lang if payload.source_lang != "auto" else None,
                user_lang=payload.user_lang,
                tts_provider=payload.speech_tts_provider,
                tts_voice=payload.tts_voice,
            )

        audio_bytes = _decode_audio(payload.audio_base64)
        transcription = await asyncio.to_thread(
            speech_pipeline.transcribe_audio,
            audio_bytes,
            filename=payload.filename,
            provider=payload.speech_stt_provider,
            language=payload.source_lang if payload.source_lang != "auto" else None,
        )

        translation: dict[str, Any] | None = None
        if transcription.text.strip():
            translation = await asyncio.to_thread(
                route_bidirectional_translation,
                transcription.text,
                user_lang=payload.user_lang,
                chat_id=payload.chat_id,
                direction=payload.direction,
                source_lang=transcription.language or payload.source_lang,
                target_lang=payload.target_lang,
                context=context,
            )

        speech_payload: dict[str, Any] | None = None
        if payload.voice:
            spoken_text = (translation or {}).get("translated") or (translation or {}).get("translated_text") or transcription.text
            artifact = await asyncio.to_thread(
                speech_pipeline.speak_text,
                spoken_text,
                provider=payload.speech_tts_provider,
                target_lang=payload.target_lang or payload.user_lang,
                voice=payload.tts_voice,
            )
            speech_payload = artifact.to_dict()
            speech_payload["audio_base64"] = base64.b64encode(artifact.audio_bytes).decode("ascii")

        return {
            "direction": payload.direction,
            "chat_id": payload.chat_id,
            "transcription": transcription.to_dict(),
            "translation": translation,
            "speech": speech_payload,
        }

    if not payload.text:
        raise HTTPException(status_code=400, detail="text or audio_base64 is required")

    if payload.send and payload.chat_id is not None and payload.direction == "outgoing":
        return await bidirectional_telegram_client.translate_outgoing_text(
            payload.chat_id,
            payload.text,
            user_lang=payload.user_lang,
            source_lang=payload.source_lang,
            send=True,
            provider=payload.provider,
            style=payload.style,
            domain=payload.domain,
            realtime=payload.realtime,
            use_memory=payload.use_memory,
            quality_gate=payload.quality_gate,
            translation_mode=payload.translation_mode,
            metadata=payload.metadata,
        )

    result = await asyncio.to_thread(
        route_bidirectional_translation,
        payload.text,
        user_lang=payload.user_lang,
        chat_id=payload.chat_id,
        direction=payload.direction,
        source_lang=payload.source_lang,
        target_lang=payload.target_lang,
        context=context,
    )

    return result


@router.post("/api/translate/consensus")
async def api_translate_consensus(payload: ConsensusTranslateRequest):
    if not payload.text:
        raise HTTPException(status_code=400, detail="text is required")

    context = {
        "provider": payload.provider,
        "style": payload.style,
        "domain": payload.domain,
        "use_memory": payload.use_memory,
        "quality_gate": payload.quality_gate,
        "preferred_providers": payload.preferred_providers,
        "offline": payload.offline,
        "metadata": payload.metadata,
    }

    result = await asyncio.to_thread(
        multi_engine_translate,
        payload.text,
        payload.source_lang,
        payload.target_lang or payload.user_lang,
        context,
    )
    result["chat_id"] = payload.chat_id
    result["user_lang"] = payload.user_lang
    return result


@router.get("/api/chats/{chat_id}/context")
async def api_chat_context(chat_id: str):
    return chat_context_manager.get_context(chat_id)


@router.post("/api/chats/{chat_id}/mode")
async def api_chat_mode(chat_id: str, payload: ChatModeRequest):
    return chat_context_manager.set_translation_mode(chat_id, payload.mode)


@router.post("/api/chats/{chat_id}/language")
async def api_chat_language(chat_id: str, payload: ChatLanguageRequest):
    return chat_context_manager.set_dominant_language(chat_id, payload.language)


@router.post("/api/chats/{chat_id}/auto")
async def api_chat_auto(chat_id: str, payload: dict[str, Any]):
    enabled = bool(payload.get("enabled", True))
    return chat_context_manager.set_auto_translate(chat_id, enabled)


async def _handle_live_payload(payload: dict[str, Any]) -> dict[str, Any]:
    direction = payload.get("direction", "incoming")
    user_lang = str(payload.get("user_lang", "en") or "en")
    chat_id = payload.get("chat_id")
    text = str(payload.get("text", "") or "")
    audio_base64 = payload.get("audio_base64")

    if audio_base64:
        audio_bytes = _decode_audio(str(audio_base64))
        voice_result = await asyncio.to_thread(
            speech_pipeline.process_voice,
            audio_bytes,
            filename=payload.get("filename"),
            provider=payload.get("speech_stt_provider"),
            language=payload.get("source_lang") if payload.get("source_lang") != "auto" else None,
            user_lang=user_lang,
            chat_id=chat_id,
            direction=direction,
            target_lang=payload.get("target_lang"),
            translate=True,
            speak=False,
            translation_context=payload,
            tts_provider=payload.get("speech_tts_provider"),
            tts_voice=payload.get("tts_voice"),
        )
        return {"type": "translation", "id": payload.get("id"), "result": voice_result.to_dict()}

    if not text:
        return {"type": "error", "id": payload.get("id"), "detail": "Text or audio_base64 is required."}

    result = await asyncio.to_thread(
        route_bidirectional_translation,
        text,
        user_lang=user_lang,
        chat_id=chat_id,
        direction=direction,
        source_lang=payload.get("source_lang", "auto"),
        target_lang=payload.get("target_lang"),
        context=payload,
    )
    return {"type": "translation", "id": payload.get("id"), "result": result}


async def _handle_caption_payload(payload: dict[str, Any]) -> dict[str, Any]:
    user_lang = str(payload.get("user_lang", "sw") or "sw")
    target_lang = payload.get("target_lang") or user_lang
    chat_id = payload.get("chat_id")
    translation_mode = payload.get("translation_mode")
    metadata = payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {}

    audio_base64 = payload.get("audio_base64")
    if audio_base64:
        audio_bytes = _decode_audio(str(audio_base64))
        frames: list[dict[str, Any]] = []
        async for frame in caption_engine.process_stream(
            _single_chunk_stream(audio_bytes),
            filename_prefix=str(payload.get("filename") or "caption"),
            provider=payload.get("provider"),
            language=payload.get("language"),
            user_lang=user_lang,
            target_lang=target_lang,
            chat_id=chat_id,
            context={
                "style": payload.get("style"),
                "domain": payload.get("domain"),
                "translation_mode": translation_mode,
                "metadata": metadata,
            },
        ):
            frames.append(frame)

        return {
            "type": "caption",
            "kind": "audio",
            "id": payload.get("id"),
            "chat_id": chat_id,
            "result": frames[-1] if frames else None,
        }

    text = str(payload.get("text", "") or "").strip()
    if not text:
        return {"type": "error", "id": payload.get("id"), "detail": "Text or audio_base64 is required."}

    result = await asyncio.to_thread(
        multi_engine_translate,
        text,
        payload.get("source_lang", "auto"),
        target_lang,
        {
            "provider": payload.get("provider"),
            "style": payload.get("style"),
            "domain": payload.get("domain"),
            "use_memory": bool(payload.get("use_memory", True)),
            "quality_gate": bool(payload.get("quality_gate", False)),
            "metadata": metadata,
            "chat_id": chat_id,
            "conversation_id": chat_id,
            "reference_id": payload.get("filename"),
            "offline": bool(payload.get("offline", False)),
        },
    )

    frame = {
        "sequence": 0,
        "transcript": text,
        "translation": result,
        "intent": result.get("intent", {}),
        "dialect": result.get("dialect", "unknown"),
        "safety": result.get("safety", {}),
        "transcription": {
            "text": text,
            "transcript": text,
            "provider": "text",
            "language": payload.get("source_lang") or "auto",
            "model": None,
            "filename": payload.get("filename"),
            "segments": [],
            "metadata": metadata,
            "translation": result,
        },
    }
    return {
        "type": "caption",
        "kind": "text",
        "id": payload.get("id"),
        "chat_id": chat_id,
        "result": frame,
    }


@router.websocket("/ws/live-translate")
async def ws_live_translate(websocket: WebSocket):
    await websocket.accept()
    try:
        while True:
            raw_message = await websocket.receive_text()
            try:
                payload = json.loads(raw_message)
            except json.JSONDecodeError:
                payload = {"text": raw_message}

            if not isinstance(payload, dict):
                await websocket.send_json({"type": "error", "detail": "Payload must be a JSON object."})
                continue

            response = await _handle_live_payload(payload)
            await websocket.send_json(response)
    except WebSocketDisconnect:
        return


@router.websocket("/ws/live-captions")
async def ws_live_captions(websocket: WebSocket):
    await websocket.accept()
    try:
        while True:
            message = await websocket.receive()
            if message.get("type") == "websocket.disconnect":
                break

            payload: dict[str, Any] | None = None

            if message.get("text") is not None:
                raw_message = str(message.get("text") or "")
                try:
                    parsed = json.loads(raw_message)
                except json.JSONDecodeError:
                    parsed = {"text": raw_message}
                if isinstance(parsed, dict):
                    payload = parsed
            elif message.get("bytes") is not None:
                payload = {
                    "audio_base64": base64.b64encode(message["bytes"]).decode("ascii"),
                }

            if not isinstance(payload, dict):
                await websocket.send_json({"type": "error", "detail": "Payload must be a JSON object or bytes frame."})
                continue

            response = await _handle_caption_payload(payload)
            await websocket.send_json(response)
    except WebSocketDisconnect:
        return
