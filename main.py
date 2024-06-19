"""Local conversation translation API server."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
from pathlib import Path
import time

from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
import uvicorn

from api import router as bidirectional_router
from config import config
from router import route_bidirectional_translation
from telegram_bridge import telegram_bridge
from telegram_client import bidirectional_telegram_client
from speech_runtime import speech_service
from translator import translator
from redis_manager import redis_manager


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("telegram-translator")

APP_DIR = Path(__file__).resolve().parent
WEB_DIR = APP_DIR / "web"
WEB_DIST = WEB_DIR / "dist"
WEB_INDEX = WEB_DIST / "index.html"
WEB_ASSETS = WEB_DIST / "assets"

app = FastAPI(title="Private Telegram Translator")
app.include_router(bidirectional_router)


class ConnectRequest(BaseModel):
    api_id: int = Field(..., ge=1)
    api_hash: str = Field(..., min_length=8)
    session_name: str = Field("telegram_translator", min_length=1)
    phone: str = ""


class CodeRequest(BaseModel):
    code: str = Field(..., min_length=1)


class PasswordRequest(BaseModel):
    password: str = Field(..., min_length=1)


class ChannelSelectRequest(BaseModel):
    channel_id: str = Field(..., min_length=1)


class SettingsRequest(BaseModel):
    target_language: str | None = None
    translation_provider: str | None = None
    translation_style: str | None = None
    translation_domain: str | None = None
    translation_router: str | None = None
    translation_mode: str | None = None
    translation_multi_provider: bool | None = None
    translation_quality_gate: bool | None = None
    conversation_memory_size: int | None = Field(default=None, ge=1, le=100)
    cache_size: int | None = Field(default=None, ge=1, le=4096)
    openai_api_key: str | None = None
    openai_translation_model: str | None = None
    deepl_api_key: str | None = None
    billing_plan: str | None = None
    billing_cycle: str | None = None
    billing_currency: str | None = None
    billing_rate_per_million_chars: float | None = Field(default=None, ge=0)
    billing_character_quota: int | None = Field(default=None, ge=0)
    billing_api_key_name: str | None = None
    billing_api_key: str | None = None
    rate_limit_per_minute: int | None = Field(default=None, ge=0)
    rate_limit_per_day: int | None = Field(default=None, ge=0)
    speech_stt_provider: str | None = None
    speech_tts_provider: str | None = None
    whisper_model: str | None = None
    openai_whisper_model: str | None = None
    coqui_tts_model: str | None = None
    coqui_tts_gpu: bool | None = None
    vosk_model_path: str | None = None
    telegram_auto_voice_reply: bool | None = None
    page_size: int | None = Field(default=None, ge=1, le=100)


class TranslateRequest(BaseModel):
    text: str = Field(..., min_length=1)
    source_lang: str = Field("auto", min_length=1)
    target_lang: str | None = None
    style: str | None = None
    domain: str | None = None
    provider: str | None = None
    conversation_id: str | None = None
    realtime: bool = False
    use_memory: bool = True
    quality_gate: bool | None = None
    reference_id: str | None = None


class BatchTranslateRequest(BaseModel):
    texts: list[str] = Field(..., min_length=1, max_length=100)
    source_lang: str = Field("auto", min_length=1)
    target_language: str | None = None
    style: str | None = None
    domain: str | None = None
    provider: str | None = None
    conversation_id: str | None = None
    realtime: bool = False
    use_memory: bool = True
    quality_gate: bool | None = None


class TranscribeRequest(BaseModel):
    audio_base64: str = Field(..., min_length=1)
    filename: str | None = None
    provider: str | None = None
    language: str | None = None
    translate: bool = True
    target_lang: str | None = None
    style: str | None = None
    domain: str | None = None
    conversation_id: str | None = None
    translation_provider: str | None = None


class SpeakRequest(BaseModel):
    text: str = Field(..., min_length=1)
    target_lang: str | None = None
    provider: str | None = None
    voice: str | None = None
    style: str | None = None
    domain: str | None = None


class TranscriptImportRequest(BaseModel):
    title: str = Field("Imported transcript", min_length=1)
    transcript: str = Field(..., min_length=1)


@app.on_event("startup")
async def _startup():
    app.state.started_at = time.monotonic()
    await redis_manager.connect()
    translator.refresh_from_config()
    await bidirectional_telegram_client.bootstrap()


@app.get("/api/status")
async def api_status():
    return telegram_bridge.status()


@app.post("/api/telegram/connect")
async def api_connect(payload: ConnectRequest):
    try:
        status = await telegram_bridge.connect(
            payload.api_id,
            payload.api_hash.strip(),
            payload.session_name.strip() or "telegram_translator",
            payload.phone.strip(),
        )
        await bidirectional_telegram_client.attach_hooks()
        return status
    except Exception as exc:
        logger.exception("Telegram connect failed")
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/telegram/request-code")
async def api_request_code(payload: dict):
    phone = str(payload.get("phone", "")).strip()
    try:
        return await telegram_bridge.request_code(phone)
    except Exception as exc:
        logger.exception("Telegram code request failed")
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/telegram/confirm-code")
async def api_confirm_code(payload: CodeRequest):
    try:
        status = await telegram_bridge.confirm_code(payload.code.strip())
        await bidirectional_telegram_client.attach_hooks()
        return status
    except Exception as exc:
        logger.exception("Telegram code confirmation failed")
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/telegram/confirm-password")
async def api_confirm_password(payload: PasswordRequest):
    try:
        status = await telegram_bridge.confirm_password(payload.password)
        await bidirectional_telegram_client.attach_hooks()
        return status
    except Exception as exc:
        logger.exception("Telegram password confirmation failed")
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/telegram/disconnect")
async def api_disconnect():
    return await telegram_bridge.disconnect()


@app.get("/api/channels")
async def api_channels():
    try:
        channels = await telegram_bridge.refresh_channels()
        return {
            "channels": channels,
            "status": telegram_bridge.status(),
        }
    except Exception as exc:
        logger.exception("Failed to load channels")
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/sources")
async def api_sources():
    try:
        sources = await telegram_bridge.refresh_channels()
        return {
            "channels": sources,
            "status": telegram_bridge.status(),
        }
    except Exception as exc:
        logger.exception("Failed to load sources")
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/channels/select")
async def api_select_channel(payload: ChannelSelectRequest):
    try:
        channel = await telegram_bridge.select_channel(payload.channel_id.strip())
        return {
            "channel": channel,
            "status": telegram_bridge.status(),
        }
    except Exception as exc:
        logger.exception("Failed to select channel")
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/sources/select")
async def api_select_source(payload: ChannelSelectRequest):
    try:
        source = await telegram_bridge.select_channel(payload.channel_id.strip())
        return {
            "channel": source,
            "status": telegram_bridge.status(),
        }
    except Exception as exc:
        logger.exception("Failed to select source")
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/messages")
async def api_messages(
    channel_id: str | None = Query(default=None),
    limit: int | None = Query(default=None, ge=1, le=100),
    before_id: int | None = Query(default=None, ge=1),
):
    try:
        messages, has_more, channel = await telegram_bridge.get_messages(
            channel_id=channel_id,
            limit=limit,
            before_id=before_id,
        )
        return {
            "messages": messages,
            "has_more": has_more,
            "channel": channel,
        }
    except Exception as exc:
        logger.exception("Failed to load messages")
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/live")
async def api_live(channel_id: str = Query(..., min_length=1)):
    return StreamingResponse(
        telegram_bridge.stream_events(channel_id),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.post("/api/settings")
async def api_settings(payload: SettingsRequest):
    if payload.target_language:
        config.set("target_language", payload.target_language)
    if payload.translation_provider:
        config.set("translation_provider", payload.translation_provider)
    if payload.translation_style:
        config.set("translation_style", payload.translation_style)
    if payload.translation_domain:
        config.set("translation_domain", payload.translation_domain)
    if payload.translation_router:
        config.set("translation_router", payload.translation_router)
    if payload.translation_mode:
        config.set("translation_mode", payload.translation_mode)
    if payload.translation_multi_provider is not None:
        config.set("translation_multi_provider", bool(payload.translation_multi_provider))
    if payload.translation_quality_gate is not None:
        config.set("translation_quality_gate", bool(payload.translation_quality_gate))
    if payload.conversation_memory_size is not None:
        config.set("conversation_memory_size", int(payload.conversation_memory_size))
    if payload.cache_size is not None:
        config.set("cache_size", int(payload.cache_size))
    if payload.openai_api_key is not None:
        config.set("openai_api_key", payload.openai_api_key)
    if payload.openai_translation_model:
        config.set("openai_translation_model", payload.openai_translation_model)
    if payload.deepl_api_key is not None:
        config.set("deepl_api_key", payload.deepl_api_key)
    if payload.billing_plan:
        config.set("billing_plan", payload.billing_plan)
    if payload.billing_cycle:
        config.set("billing_cycle", payload.billing_cycle)
    if payload.billing_currency:
        config.set("billing_currency", payload.billing_currency)
    if payload.billing_rate_per_million_chars is not None:
        config.set("billing_rate_per_million_chars", float(payload.billing_rate_per_million_chars))
    if payload.billing_character_quota is not None:
        config.set("billing_character_quota", int(payload.billing_character_quota))
    if payload.billing_api_key_name is not None:
        config.set("billing_api_key_name", payload.billing_api_key_name)
    if payload.billing_api_key is not None:
        config.set("billing_api_key", payload.billing_api_key)
    if payload.rate_limit_per_minute is not None:
        config.set("rate_limit_per_minute", int(payload.rate_limit_per_minute))
    if payload.rate_limit_per_day is not None:
        config.set("rate_limit_per_day", int(payload.rate_limit_per_day))
    if payload.speech_stt_provider:
        config.set("speech_stt_provider", payload.speech_stt_provider)
    if payload.speech_tts_provider:
        config.set("speech_tts_provider", payload.speech_tts_provider)
    if payload.whisper_model:
        config.set("whisper_model", payload.whisper_model)
    if payload.openai_whisper_model:
        config.set("openai_whisper_model", payload.openai_whisper_model)
    if payload.coqui_tts_model:
        config.set("coqui_tts_model", payload.coqui_tts_model)
    if payload.coqui_tts_gpu is not None:
        config.set("coqui_tts_gpu", bool(payload.coqui_tts_gpu))
    if payload.vosk_model_path is not None:
        config.set("vosk_model_path", payload.vosk_model_path)
    if payload.telegram_auto_voice_reply is not None:
        config.set("telegram_auto_voice_reply", bool(payload.telegram_auto_voice_reply))
    if payload.page_size is not None:
        config.set("telegram_page_size", int(payload.page_size))
    translator.refresh_from_config()
    return {
        "target_language": config.get("target_language", "en"),
        "translation_provider": config.get("translation_provider", "google"),
        "translation_style": config.get("translation_style", "neutral"),
        "translation_domain": config.get("translation_domain", "general"),
        "translation_router": config.get("translation_router", "smart"),
        "translation_mode": config.get("translation_mode", "online"),
        "translation_multi_provider": bool(config.get("translation_multi_provider", False)),
        "translation_quality_gate": bool(config.get("translation_quality_gate", False)),
        "conversation_memory_size": int(config.get("conversation_memory_size", 12)),
        "cache_size": int(config.get("cache_size", 256)),
        "has_openai_api_key": bool(config.get("openai_api_key") or ""),
        "has_deepl_api_key": bool(config.get("deepl_api_key") or ""),
        "billing_plan": config.get("billing_plan", "starter"),
        "billing_cycle": config.get("billing_cycle", "monthly"),
        "billing_currency": config.get("billing_currency", "USD"),
        "billing_rate_per_million_chars": float(config.get("billing_rate_per_million_chars", 12.0)),
        "billing_character_quota": int(config.get("billing_character_quota", 1000000)),
        "billing_api_key_name": config.get("billing_api_key_name", "Primary API key"),
        "billing_api_key": config.get("billing_api_key", ""),
        "rate_limit_per_minute": int(config.get("rate_limit_per_minute", 120)),
        "rate_limit_per_day": int(config.get("rate_limit_per_day", 50000)),
        "speech_stt_provider": config.get("speech_stt_provider", "whisper"),
        "speech_tts_provider": config.get("speech_tts_provider", "coqui"),
        "whisper_model": config.get("whisper_model", "base"),
        "openai_translation_model": config.get("openai_translation_model", "gpt-4.1-mini"),
        "openai_whisper_model": config.get("openai_whisper_model", "whisper-1"),
        "coqui_tts_model": config.get("coqui_tts_model", "tts_models/en/ljspeech/tacotron2-DDC"),
        "coqui_tts_gpu": bool(config.get("coqui_tts_gpu", False)),
        "vosk_model_path": config.get("vosk_model_path", ""),
        "telegram_auto_voice_reply": bool(config.get("telegram_auto_voice_reply", False)),
        "page_size": config.get("telegram_page_size", 30),
    }


@app.get("/api/providers")
async def api_providers():
    translation_providers = translator.available_providers()
    speech_providers = speech_service.available_providers()
    return {
        "providers": [provider["name"] for provider in translation_providers],
        "translation": translation_providers,
        "speech": speech_providers,
        "current": config.get("translation_provider", "google")
    }


@app.post("/api/translate")
async def api_translate(payload: TranslateRequest):
    try:
        return await asyncio.to_thread(
            route_bidirectional_translation,
            payload.text,
            user_lang=payload.target_lang or config.get("target_language", "en"),
            chat_id=payload.conversation_id,
            direction="incoming",
            source_lang=payload.source_lang or "auto",
            target_lang=payload.target_lang,
            context={
                "provider": payload.provider,
                "style": payload.style,
                "domain": payload.domain,
                "realtime": payload.realtime,
                "use_memory": payload.use_memory,
                "quality_gate": payload.quality_gate,
                "reference_id": payload.reference_id
                or hashlib.sha1(
                    f"{payload.source_lang}|{payload.target_lang or ''}|{payload.text}".encode("utf-8")
                ).hexdigest(),
            },
        )
    except Exception as exc:
        logger.exception("Translation failed")
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/translate/batch")
async def api_translate_batch(payload: BatchTranslateRequest):
    try:
        results = []
        for text in payload.texts:
            res = await asyncio.to_thread(
                translator.process_text,
                text,
                target_lang=payload.target_language,
                source_lang=payload.source_lang,
                style=payload.style,
                domain=payload.domain,
                conversation_id=payload.conversation_id,
                provider=payload.provider,
                realtime=payload.realtime,
                use_memory=payload.use_memory,
                quality_gate=payload.quality_gate,
                reference_id=hashlib.sha1(text.encode("utf-8")).hexdigest(),
            )
            results.append(res)
        return {"translations": results, "count": len(results)}
    except Exception as exc:
        logger.exception("Batch translation failed")
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/transcribe")
async def api_transcribe(payload: TranscribeRequest):
    try:
        audio_bytes = base64.b64decode(payload.audio_base64, validate=True)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid audio payload: {exc}") from exc

    try:
        transcription = await asyncio.to_thread(
            speech_service.transcribe_audio,
            audio_bytes,
            filename=payload.filename,
            provider=payload.provider,
            language=payload.language,
        )
        response: dict[str, object] = {
            **transcription.to_dict(),
            "transcript": transcription.text,
            "text": transcription.text,
        }

        if payload.translate and transcription.text.strip():
            translation = await asyncio.to_thread(
                translator.process_text,
                transcription.text,
                target_lang=payload.target_lang,
                source_lang=payload.language or "auto",
                style=payload.style,
                domain=payload.domain,
                conversation_id=payload.conversation_id,
                provider=payload.translation_provider,
                realtime=True,
                use_memory=True,
                reference_id=payload.filename or hashlib.sha1(audio_bytes).hexdigest(),
                metadata={
                    "filename": payload.filename,
                    "transcription_provider": transcription.provider,
                },
            )
            response["translation"] = translation

        return response
    except Exception as exc:
        logger.exception("Audio transcription failed")
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/speak")
async def api_speak(payload: SpeakRequest):
    try:
        artifact = await asyncio.to_thread(
            speech_service.speak_text,
            payload.text,
            provider=payload.provider,
            target_lang=payload.target_lang,
            voice=payload.voice,
            style=payload.style,
            domain=payload.domain,
        )
        return Response(
            content=artifact.audio_bytes,
            media_type=artifact.mime_type,
            headers={
                "X-Speech-Provider": artifact.provider,
                "X-Speech-Format": artifact.format,
            },
        )
    except Exception as exc:
        logger.exception("Audio synthesis failed")
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/metrics")
async def api_metrics():
    started_at = getattr(app.state, "started_at", None)
    uptime_seconds = round(time.monotonic() - started_at, 3) if started_at is not None else None
    translation_snapshot = translator.metrics_snapshot()
    translation_totals = translation_snapshot.get("totals", {})
    billable_characters = int(translation_totals.get("billable_characters", 0) or 0)
    total_characters = int(translation_totals.get("characters", 0) or 0)
    rate_per_million = float(config.get("billing_rate_per_million_chars", 12.0) or 0.0)
    character_quota = int(config.get("billing_character_quota", 1000000) or 0)
    estimated_cost = round((billable_characters / 1_000_000) * rate_per_million, 4)
    usage_percent = round((billable_characters / character_quota) * 100, 2) if character_quota else 0.0
    return {
        "translation": translation_snapshot,
        "memory": translator.memory_snapshot(),
        "speech": speech_service.metrics_snapshot(),
        "billing": {
            "plan": config.get("billing_plan", "starter"),
            "cycle": config.get("billing_cycle", "monthly"),
            "currency": config.get("billing_currency", "USD"),
            "rate_per_million_chars": rate_per_million,
            "character_quota": character_quota,
            "characters": total_characters,
            "billable_characters": billable_characters,
            "estimated_cost": estimated_cost,
            "usage_percent": usage_percent,
            "api_key_name": config.get("billing_api_key_name", "Primary API key"),
            "has_api_key": bool(config.get("billing_api_key") or ""),
            "rate_limit_per_minute": int(config.get("rate_limit_per_minute", 120) or 0),
            "rate_limit_per_day": int(config.get("rate_limit_per_day", 50000) or 0),
        },
        "providers": {
            "translation": translator.available_providers(),
            "speech": speech_service.available_providers(),
        },
        "uptime_seconds": uptime_seconds,
    }


@app.websocket("/ws/translate/live")
async def ws_translate_live(websocket: WebSocket):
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

            text = str(payload.get("text", "")).strip()
            if not text:
                await websocket.send_json({"type": "error", "detail": "Text is required."})
                continue

            result = await asyncio.to_thread(
                route_bidirectional_translation,
                text,
                user_lang=payload.get("target_lang") or config.get("target_language", "en"),
                chat_id=payload.get("conversation_id"),
                direction=str(payload.get("direction", "incoming")),
                source_lang=payload.get("source_lang", "auto"),
                target_lang=payload.get("target_lang"),
                context={
                    "provider": payload.get("provider"),
                    "style": payload.get("style"),
                    "domain": payload.get("domain"),
                    "realtime": bool(payload.get("realtime", True)),
                    "use_memory": bool(payload.get("use_memory", True)),
                    "quality_gate": payload.get("quality_gate"),
                    "reference_id": payload.get("reference_id"),
                    "metadata": payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {},
                },
            )
            await websocket.send_json(
                {
                    "type": "translation",
                    "id": payload.get("id"),
                    "result": result,
                }
            )
    except WebSocketDisconnect:
        return


@app.post("/api/transcripts/import")
async def api_import_transcript(payload: TranscriptImportRequest):
    try:
        return await telegram_bridge.import_transcript(
            payload.title.strip(),
            payload.transcript,
        )
    except Exception as exc:
        logger.exception("Transcript import failed")
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/", include_in_schema=False)
async def root():
    if WEB_INDEX.exists():
        return FileResponse(WEB_INDEX)

    return HTMLResponse(
        """
        <html>
          <head>
            <meta charset="utf-8" />
            <meta name="viewport" content="width=device-width, initial-scale=1" />
            <title>Private Conversation Translator</title>
            <style>
              body {
                margin: 0;
                font-family: Segoe UI, sans-serif;
                background: #0b1020;
                color: #e5e7eb;
                display: grid;
                place-items: center;
                min-height: 100vh;
                padding: 24px;
              }
              .card {
                max-width: 720px;
                background: rgba(15, 23, 42, 0.92);
                border: 1px solid rgba(148, 163, 184, 0.2);
                border-radius: 18px;
                padding: 28px;
                box-shadow: 0 30px 80px rgba(0, 0, 0, 0.35);
              }
              code {
                background: rgba(255,255,255,0.08);
                padding: 2px 6px;
                border-radius: 6px;
              }
            </style>
          </head>
          <body>
            <div class="card">
              <h1>Private Conversation Translator</h1>
              <p>The local API server is running, but the React build is not present yet.</p>
              <p>Install the frontend dependencies and start the web app with:</p>
              <p><code>npm install</code> then <code>npm run dev</code></p>
              <p>Or build the frontend and serve it from this server with <code>npm run build</code>.</p>
            </div>
          </body>
        </html>
        """,
    )


if WEB_ASSETS.exists():
    app.mount("/assets", StaticFiles(directory=str(WEB_ASSETS)), name="assets")


@app.get("/{path:path}", include_in_schema=False)
async def spa(path: str):
    if path == "api" or path.startswith("api/"):
        raise HTTPException(status_code=404)

    if WEB_INDEX.exists():
        return FileResponse(WEB_INDEX)

    raise HTTPException(status_code=404)


def main():
    uvicorn.run(
        app,
        host=str(config.get("server_host", "127.0.0.1")),
        port=int(config.get("server_port", 8000)),
        reload=False,
        log_level="info",
    )


if __name__ == "__main__":
    main()
