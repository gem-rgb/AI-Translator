"""Bidirectional Telegram integration built on top of the local bridge."""

from __future__ import annotations

import io
import base64
import logging
from typing import Any

from config import config
from context_manager import chat_context_manager
from router import route_bidirectional_translation
from speech import speech_pipeline
from telegram_bridge import telegram_bridge as legacy_bridge

logger = logging.getLogger(__name__)


class BidirectionalTelegramClient:
    """Add outgoing translation and command handling to the existing Telegram bridge."""

    def __init__(
        self,
        bridge=legacy_bridge,
        contexts=chat_context_manager,
        speech=speech_pipeline,
    ):
        self.bridge = bridge
        self.contexts = contexts
        self.speech = speech
        self._hooks_installed = False
        self._wrapped_client_id: int | None = None
        self._send_message_original = None

    async def bootstrap(self):
        status = await self.bridge.bootstrap_from_config()
        await self.attach_hooks()
        return status

    def _default_user_lang(self) -> str:
        return str(config.get("target_language", "en") or "en")

    def _ensure_outgoing_hooks(self) -> None:
        client = getattr(self.bridge, "_client", None)
        if client is None:
            return

        client_id = id(client)
        if self._wrapped_client_id == client_id:
            return

        original_send_message = client.send_message
        bridge = self

        async def send_message_wrapper(entity, message=None, *args, **kwargs):
            skip_translation = bool(kwargs.pop("_skip_translation", False))
            if skip_translation or not isinstance(message, str) or not message.strip():
                return await original_send_message(entity, message, *args, **kwargs)

            chat_id = kwargs.pop("chat_id", None)
            if chat_id is None:
                try:
                    chat_id = await client.get_peer_id(entity)
                except Exception:
                    chat_id = entity

            normalized = message.strip().lower()
            if normalized.startswith("/"):
                await bridge.apply_command(chat_id, message)
                bridge.bridge.mark_pending_outgoing_command(chat_id, message)
                sent_message = None
                try:
                    sent_message = await original_send_message(entity, message, *args, **kwargs)
                    if getattr(sent_message, "id", None) is not None:
                        bridge.bridge.remember_outgoing_message(chat_id, sent_message.id)
                finally:
                    bridge.bridge.clear_pending_outgoing_command(chat_id, message)
                return sent_message

            target_lang = kwargs.pop("target_lang", None) or bridge.contexts.resolve_language(
                chat_id,
                fallback=bridge._default_user_lang(),
            )
            source_lang = kwargs.pop("source_lang", "auto")
            user_lang = kwargs.pop("user_lang", None) or bridge._default_user_lang()
            translation_context = dict(kwargs.pop("translation_context", {}) or {})
            translation_context.update(
                {
                    "chat_id": chat_id,
                    "translation_mode": (
                        bridge.contexts.get_context(chat_id).get("translation_mode", "auto")
                        if chat_id is not None
                        else "auto"
                    ),
                    "target_lang": target_lang,
                    "translator": getattr(bridge.bridge, "_translator", None),
                    "send": True,
                }
            )

            try:
                result = route_bidirectional_translation(
                    message,
                    user_lang=user_lang,
                    chat_id=chat_id,
                    direction="outgoing",
                    source_lang=source_lang,
                    target_lang=target_lang,
                    context=translation_context,
                )
                payload = result.get("translated") or result.get("translated_text") or message
            except Exception:
                logger.exception("Outgoing translation failed; sending original text")
                payload = message

            return await original_send_message(entity, payload, *args, **kwargs)

        client.send_message = send_message_wrapper
        self._send_message_original = original_send_message
        self._wrapped_client_id = client_id
        self._hooks_installed = True

    async def attach_hooks(self):
        self._ensure_outgoing_hooks()

    def parse_command(self, chat_id: str | int | None, text: str) -> dict[str, Any] | None:
        normalized = (text or "").strip().lower()
        if normalized == "/auto_on":
            return {"command": "auto_on", "chat_id": str(chat_id) if chat_id is not None else None}
        if normalized == "/auto_off":
            return {"command": "auto_off", "chat_id": str(chat_id) if chat_id is not None else None}
        if normalized.startswith("/set_lang "):
            lang = normalized.split(" ", 1)[1].strip()
            if lang:
                return {"command": "set_lang", "chat_id": str(chat_id) if chat_id is not None else None, "language": lang}
        if normalized.startswith("/mode "):
            mode = normalized.split(" ", 1)[1].strip()
            if mode in {"auto", "manual", "always"}:
                return {"command": "mode", "chat_id": str(chat_id) if chat_id is not None else None, "mode": mode}
        return None

    async def apply_command(self, chat_id: str | int | None, text: str) -> dict[str, Any]:
        command = self.parse_command(chat_id, text)
        if command is None:
            return {"accepted": False, "message": "No command detected."}

        chat_key = command.get("chat_id")
        if command["command"] == "auto_on" and chat_key is not None:
            context = self.contexts.set_auto_translate(chat_key, True)
            return {"accepted": True, "message": "Auto translation enabled.", "context": context}
        if command["command"] == "auto_off" and chat_key is not None:
            context = self.contexts.set_auto_translate(chat_key, False)
            return {"accepted": True, "message": "Auto translation disabled.", "context": context}
        if command["command"] == "set_lang" and chat_key is not None:
            context = self.contexts.set_dominant_language(chat_key, command["language"])
            return {"accepted": True, "message": f"Chat language set to {command['language']}.", "context": context}
        if command["command"] == "mode" and chat_key is not None:
            context = self.contexts.set_translation_mode(chat_key, command["mode"])
            return {"accepted": True, "message": f"Translation mode set to {command['mode']}.", "context": context}

        return {"accepted": False, "message": "Command ignored."}

    async def translate_outgoing_text(
        self,
        chat_id: str | int,
        text: str,
        *,
        user_lang: str | None = None,
        source_lang: str = "auto",
        send: bool = False,
        **context: Any,
    ) -> dict[str, Any]:
        stripped_text = (text or "").strip()
        if stripped_text.startswith("/"):
            await self.apply_command(chat_id, stripped_text)
            if send and getattr(self.bridge, "_client", None) is not None:
                sender = self._send_message_original or self.bridge._client.send_message
                self.bridge.mark_pending_outgoing_command(chat_id, text)
                sent_message = None
                try:
                    sent_message = await sender(chat_id, text)
                    if getattr(sent_message, "id", None) is not None:
                        self.bridge.remember_outgoing_message(chat_id, sent_message.id)
                finally:
                    self.bridge.clear_pending_outgoing_command(chat_id, text)

            return {
                "original": text,
                "translated": text,
                "source_lang": source_lang,
                "target_lang": self.contexts.resolve_language(chat_id, fallback=user_lang or self._default_user_lang()),
                "provider": "passthrough",
                "route": "command_passthrough",
                "style": context.get("style") or config.get("translation_style", "neutral"),
                "domain": context.get("domain") or config.get("translation_domain", "general"),
                "conversation_id": str(chat_id) if chat_id is not None else None,
                "was_translated": False,
                "filter_reason": "command",
                "memory_used": False,
                "from_cache": False,
                "quality_gate": bool(context.get("quality_gate", False)),
                "latency_ms": 0.0,
                "provider_candidates": [],
                "provider_errors": [],
                "metadata": context,
                "detected_lang": "auto",
                "confidence": 0.0,
                "needs_translation": False,
                "direction": "outgoing",
                "route_decision": {
                    "provider": "passthrough",
                    "reason": "command_passthrough",
                },
                "chat_context": self.contexts.get_context(chat_id) if chat_id is not None else {},
                "bidirectional": True,
                "chat_id": str(chat_id) if chat_id is not None else None,
                "user_lang": (user_lang or self._default_user_lang()).strip().lower().replace("_", "-"),
            }

        target_lang = self.contexts.resolve_language(chat_id, fallback=user_lang or self._default_user_lang())
        result = route_bidirectional_translation(
            text,
            user_lang=user_lang or self._default_user_lang(),
            chat_id=chat_id,
            direction="outgoing",
            source_lang=source_lang,
            target_lang=target_lang,
            context={
                **context,
                "chat_id": chat_id,
                "translation_mode": self.contexts.get_context(chat_id).get("translation_mode", "auto"),
                "target_lang": target_lang,
                "translator": getattr(self.bridge, "_translator", None),
            },
        )

        if send and getattr(self.bridge, "_client", None) is not None:
            payload = result["translated"] if result.get("needs_translation") else text
            sender = self._send_message_original or self.bridge._client.send_message
            await sender(chat_id, payload)

        return result

    async def translate_incoming_text(
        self,
        chat_id: str | int,
        text: str,
        *,
        user_lang: str | None = None,
        **context: Any,
    ) -> dict[str, Any]:
        result = route_bidirectional_translation(
            text,
            user_lang=user_lang or self._default_user_lang(),
            chat_id=chat_id,
            direction="incoming",
            source_lang=context.pop("source_lang", "auto"),
            target_lang=user_lang or self._default_user_lang(),
            context={
                **context,
                "chat_id": chat_id,
                "translation_mode": self.contexts.get_context(chat_id).get("translation_mode", "auto"),
                "translator": getattr(self.bridge, "_translator", None),
            },
        )
        return result

    async def translate_voice(
        self,
        audio_bytes: bytes,
        *,
        filename: str | None = None,
        provider: str | None = None,
        language: str | None = None,
        chat_id: str | int | None = None,
        user_lang: str | None = None,
        direction: str = "incoming",
        translate: bool = True,
        speak: bool = False,
        tts_provider: str | None = None,
        tts_voice: str | None = None,
    ) -> dict[str, Any]:
        transcription = self.speech.transcribe_audio(
            audio_bytes,
            filename=filename,
            provider=provider,
            language=language,
        )
        target = self.contexts.resolve_language(chat_id, fallback=user_lang or self._default_user_lang()) if chat_id is not None else (user_lang or self._default_user_lang())
        translation: dict[str, Any] | None = None
        speech_payload: dict[str, Any] | None = None
        speech_audio_base64: str | None = None

        if translate and transcription.text.strip():
            translation = route_bidirectional_translation(
                transcription.text,
                user_lang=user_lang or self._default_user_lang(),
                chat_id=chat_id,
                direction=direction,
                source_lang=transcription.language or "auto",
                target_lang=target,
                context={
                    "chat_id": chat_id,
                    "translation_mode": self.contexts.get_context(chat_id).get("translation_mode", "auto") if chat_id is not None else "auto",
                    "voice": True,
                    "reference_id": filename,
                    "translator": getattr(self.bridge, "_translator", None),
                },
            )

        if speak:
            spoken_text = (translation or {}).get("translated") or (translation or {}).get("translated_text") or transcription.text
            artifact = self.speech.speak_text(
                spoken_text,
                provider=tts_provider,
                target_lang=target,
                voice=tts_voice,
            )
            speech_payload = artifact.to_dict()
            speech_audio_base64 = base64.b64encode(artifact.audio_bytes).decode("ascii")

        return {
            "transcription": transcription.to_dict(),
            "translation": translation,
            "speech": speech_payload,
            "speech_audio_base64": speech_audio_base64,
            "direction": direction,
            "chat_id": str(chat_id) if chat_id is not None else None,
        }

    async def send_translated_voice(
        self,
        chat_id: str | int,
        audio_bytes: bytes,
        *,
        filename: str | None = None,
        provider: str | None = None,
        language: str | None = None,
        user_lang: str | None = None,
        tts_provider: str | None = None,
        tts_voice: str | None = None,
    ) -> dict[str, Any]:
        payload = await self.translate_voice(
            audio_bytes,
            filename=filename,
            provider=provider,
            language=language,
            chat_id=chat_id,
            user_lang=user_lang,
            direction="outgoing",
            translate=True,
            speak=True,
            tts_provider=tts_provider,
            tts_voice=tts_voice,
        )
        client = getattr(self.bridge, "_client", None)
        if client is not None and payload.get("speech_audio_base64"):
            audio_bytes_out = base64.b64decode(payload["speech_audio_base64"], validate=True)
            audio_buffer = io.BytesIO(audio_bytes_out)
            audio_buffer.name = f"translation_{chat_id}.ogg"
            await client.send_file(
                chat_id,
                audio_buffer,
                voice_note=True,
            )
        return payload


bidirectional_telegram_client = BidirectionalTelegramClient()
