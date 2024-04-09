"""Conversation source access and live translation bridge."""

from __future__ import annotations

import asyncio
import io
import json
import logging
from collections import deque
from pathlib import Path

try:
    from telethon import TelegramClient, events, errors
    from telethon.utils import get_display_name
except ImportError as exc:  # pragma: no cover - clear runtime error if deps are missing
    raise RuntimeError(
        "Telegram support requires telethon. Install dependencies with "
        "'pip install -r requirements.txt'."
    ) from exc

from conversation_sources import (
    ImportedSourceStore,
    SOURCE_KIND_TRANSCRIPT,
    build_imported_transcript,
)
from config import CONFIG_DIR, config
from context_manager import chat_context_manager
from router import route_bidirectional_translation
from speech_runtime import speech_service
from translator import translator
from redis_manager import redis_manager


logger = logging.getLogger(__name__)

_SKIP_REASONS = {"empty", "pure_url", "email", "handle", "path", "numeric", "symbols"}


class TelegramBridge:
    """Stateful helper around Telethon, transcripts, and the translation engine."""

    def __init__(self):
        self._translator = translator
        self._client = None
        self._source_store = ImportedSourceStore()
        self._imported_sources = self._source_store.load()

        self._api_id = None
        self._api_hash = None
        self._session_name = None
        self._session_path = None

        self._connected = False
        self._authorized = False
        self._state = "idle"
        self._message = "Configure Telegram credentials or import a transcript to begin."
        self._last_error = ""

        self._pending_phone = ""
        self._telegram_channels = []
        self._telegram_cache = {}
        self._channels = []
        self._channel_cache = {}
        self._selected_channel_id = str(
            config.get("selected_source_id")
            or config.get("telegram_selected_channel")
            or ""
        )
        self._selected_channel_title = ""
        self._selected_channel_kind = ""

        # Subscribers are stored as (channel_id, queue) pairs.
        self._subscribers = []
        self._handlers_registered = False
        self._recent_outgoing_message_ids = set()
        self._recent_outgoing_message_order = deque(maxlen=256)
        self._pending_outgoing_command_keys = set()

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def _session_file(self, session_name):
        base = Path(CONFIG_DIR) / "telegram"
        base.mkdir(parents=True, exist_ok=True)
        session = (session_name or "telegram_translator").strip() or "telegram_translator"
        return str(base / session)

    def _ensure_client(self, api_id, api_hash, session_name):
        api_id = int(api_id)
        session_path = self._session_file(session_name)

        if (
            self._client is not None
            and self._api_id == api_id
            and self._api_hash == api_hash
            and self._session_name == session_name
        ):
            return

        self._client = TelegramClient(session_path, api_id, api_hash)
        self._handlers_registered = False
        self._api_id = api_id
        self._api_hash = api_hash
        self._session_name = session_name
        self._session_path = session_path

    def _register_handlers(self):
        if self._client is None or self._handlers_registered:
            return

        @self._client.on(events.NewMessage)
        async def _on_new_message(event):
            await self._handle_event(event, "message")

        @self._client.on(events.MessageEdited)
        async def _on_message_edited(event):
            await self._handle_event(event, "edited")

        @self._client.on(events.NewMessage(outgoing=True))
        async def _on_outgoing_message(event):
            await self._handle_outgoing_event(event)

        self._handlers_registered = True

    def _refresh_source_catalog(self):
        imported_cache = {
            source_id: {
                "entity": None,
                "meta": source.meta,
                "kind": source.kind,
                "source": source,
            }
            for source_id, source in self._imported_sources.items()
        }

        self._channels = [
            *self._telegram_channels,
            *[source.meta for source in self._imported_sources.values()],
        ]
        self._channel_cache = {**self._telegram_cache, **imported_cache}

    def _source_entry(self, channel_id):
        return self._channel_cache.get(str(channel_id))

    async def _load_telegram_channels(self):
        if self._client is None or not self._authorized:
            self._telegram_channels = []
            self._telegram_cache = {}
            return []

        dialogs = await self._client.get_dialogs()
        channels = []
        cache = {}

        for dialog in dialogs:
            entity = getattr(dialog, "entity", None)
            if entity is None or not getattr(dialog, "is_channel", False):
                continue
            if getattr(entity, "megagroup", False):
                continue

            peer_id = str(await self._client.get_peer_id(entity))
            title = get_display_name(entity) or getattr(entity, "title", peer_id)
            username = getattr(entity, "username", None)
            preview_message = getattr(dialog, "message", None)
            preview = self._extract_text(preview_message) if preview_message else ""
            if preview:
                preview = " ".join(preview.split())

            meta = {
                "id": peer_id,
                "title": title,
                "username": username,
                "kind": "channel",
                "last_message": preview[:160] if preview else "",
                "last_message_id": getattr(preview_message, "id", None),
            }

            channels.append(meta)
            cache[peer_id] = {
                "entity": entity,
                "meta": meta,
                "kind": "channel",
            }

        self._telegram_channels = channels
        self._telegram_cache = cache
        return channels

    async def _restore_selected_source(self):
        saved_source = str(config.get("selected_source_id") or config.get("telegram_selected_channel") or "")

        for candidate in (saved_source, self._selected_channel_id):
            if candidate and candidate in self._channel_cache:
                if candidate != self._selected_channel_id:
                    await self.select_channel(candidate, persist=False)
                else:
                    meta = self._channel_cache[candidate]["meta"]
                    self._selected_channel_title = meta["title"]
                    self._selected_channel_kind = meta.get("kind", "channel")
                    self._state = "ready"
                    self._message = f"Selected {self._selected_channel_title}."
                return

        if self._channels:
            await self.select_channel(self._channels[0]["id"], persist=True)
            return

        self._selected_channel_id = ""
        self._selected_channel_title = ""
        self._selected_channel_kind = ""
        config.set("selected_source_id", "")
        config.set("telegram_selected_channel", "")

        if self._authorized:
            self._state = "ready"
            self._message = "Connected, but no conversation sources were found."
        elif self._imported_sources:
            self._state = "ready"
            self._message = "Imported transcript sources are available."
        else:
            self._state = "awaiting_setup"
            self._message = "Import a transcript or enter Telegram API credentials to begin."

    async def bootstrap_from_config(self):
        """Connect to an existing session if credentials were saved."""
        api_id = config.get("telegram_api_id", "")
        api_hash = config.get("telegram_api_hash", "")
        session_name = config.get("telegram_session_name", "telegram_translator")

        if not api_id or not api_hash:
            self._state = "awaiting_setup"
            self._message = "Import a transcript or enter Telegram API ID and API hash to begin."
            self._refresh_source_catalog()
            await self._restore_selected_source()
            return self.status()

        try:
            await self._connect_existing(api_id, api_hash, session_name)
            return self.status()
        except Exception as exc:
            self._state = "error"
            self._last_error = str(exc)
            self._message = f"Telegram bootstrap failed: {exc}"
            logger.exception("Telegram bootstrap failed")
            return self.status()

    async def _connect_existing(self, api_id, api_hash, session_name):
        self._ensure_client(api_id, api_hash, session_name)
        self._register_handlers()

        await self._client.connect()
        self._connected = True
        self._authorized = await self._client.is_user_authorized()

        if self._authorized:
            self._state = "ready"
            self._message = "Telegram session restored."
            await self.refresh_channels()
            return

        self._state = "awaiting_phone"
        self._message = "Connected. Provide your phone number to request a login code."

    async def connect(self, api_id, api_hash, session_name, phone=""):
        """Connect using supplied Telegram application credentials."""
        config.set("telegram_api_id", int(api_id))
        config.set("telegram_api_hash", api_hash)
        config.set("telegram_session_name", session_name or "telegram_translator")
        if phone:
            config.set("telegram_phone", phone)

        await self._connect_existing(api_id, api_hash, session_name)

        if self._authorized:
            return self.status()

        if phone:
            return await self.request_code(phone)

        return self.status()

    async def disconnect(self):
        """Disconnect the current client without deleting the session file."""
        if self._client is not None:
            try:
                await self._client.disconnect()
            except Exception:
                pass

        self._connected = False
        self._authorized = False
        self._state = "disconnected"
        self._message = "Disconnected from Telegram."
        self._client = None
        self._telegram_channels = []
        self._telegram_cache = {}
        self._pending_phone = ""
        self._refresh_source_catalog()
        await self._restore_selected_source()
        if self._selected_channel_kind != SOURCE_KIND_TRANSCRIPT and not self._authorized:
            self._selected_channel_id = ""
            self._selected_channel_title = ""
            self._selected_channel_kind = ""
        return self.status()

    # ------------------------------------------------------------------
    # Authentication flow
    # ------------------------------------------------------------------

    async def request_code(self, phone):
        if self._client is None:
            raise RuntimeError("Connect Telegram credentials before requesting a code.")

        phone = (phone or "").strip()
        if not phone:
            raise RuntimeError("Phone number is required.")

        self._pending_phone = phone
        config.set("telegram_phone", phone)

        try:
            await self._client.send_code_request(phone)
        except Exception as exc:
            self._state = "error"
            self._last_error = str(exc)
            self._message = f"Failed to send login code: {exc}"
            logger.exception("Failed to send login code")
            raise

        self._state = "awaiting_code"
        self._message = f"Login code sent to {phone}."
        return self.status()

    async def confirm_code(self, code):
        if self._client is None:
            raise RuntimeError("Telegram client is not connected.")
        if not self._pending_phone:
            raise RuntimeError("Request a login code first.")

        code = (code or "").strip()
        if not code:
            raise RuntimeError("Login code is required.")

        try:
            await self._client.sign_in(self._pending_phone, code)
        except errors.SessionPasswordNeededError:
            self._state = "awaiting_password"
            self._message = "Two-factor password required."
            return self.status()
        except Exception as exc:
            self._state = "awaiting_code"
            self._last_error = str(exc)
            self._message = f"Login code failed: {exc}"
            logger.exception("Telegram code verification failed")
            raise

        self._authorized = True
        self._state = "ready"
        self._message = "Telegram connected."
        self._pending_phone = ""
        await self.refresh_channels()
        return self.status()

    async def confirm_password(self, password):
        if self._client is None:
            raise RuntimeError("Telegram client is not connected.")

        password = (password or "").strip()
        if not password:
            raise RuntimeError("Password is required.")

        try:
            await self._client.sign_in(password=password)
        except Exception as exc:
            self._state = "awaiting_password"
            self._last_error = str(exc)
            self._message = f"Password verification failed: {exc}"
            logger.exception("Telegram password verification failed")
            raise

        self._authorized = True
        self._state = "ready"
        self._message = "Telegram connected."
        self._pending_phone = ""
        await self.refresh_channels()
        return self.status()

    # ------------------------------------------------------------------
    # Channels
    # ------------------------------------------------------------------

    async def refresh_channels(self):
        """Load sources visible to the current account."""
        await self._load_telegram_channels()
        self._refresh_source_catalog()
        await self._restore_selected_source()
        return self._channels

    async def select_channel(self, channel_id, persist=True):
        channel_id = str(channel_id)
        channel = self._source_entry(channel_id)
        if channel is None:
            await self.refresh_channels()
            channel = self._source_entry(channel_id)
        if channel is None:
            raise RuntimeError("Conversation source not found.")

        meta = channel["meta"]
        kind = meta.get("kind", "channel")
        if kind != SOURCE_KIND_TRANSCRIPT and (self._client is None or not self._authorized):
            raise RuntimeError("Connect to Telegram before selecting a channel.")

        self._selected_channel_id = channel_id
        self._selected_channel_title = meta["title"]
        self._selected_channel_kind = kind
        self._message = f"Selected {self._selected_channel_title}."

        if persist:
            config.set("selected_source_id", channel_id)
            config.set("telegram_selected_channel", channel_id)

        self._state = "ready"
        return meta

    async def import_transcript(self, title, transcript):
        source = build_imported_transcript(title, transcript)
        self._imported_sources[source.id] = source
        self._source_store.save(self._imported_sources)
        self._refresh_source_catalog()
        await self.select_channel(source.id, persist=True)
        self._state = "ready"
        self._message = f"Imported {source.title}."
        return {
            "source": source.meta,
            "status": self.status(),
        }

    # ------------------------------------------------------------------
    # Message history
    # ------------------------------------------------------------------

    def _extract_text(self, message):
        if message is None:
            return ""

        for attr in ("raw_text", "message", "text"):
            value = getattr(message, attr, None)
            if isinstance(value, str) and value.strip():
                return value.strip()
        return ""

    def _is_voice_media(self, message) -> bool:
        if message is None:
            return False

        if bool(getattr(message, "voice", False)):
            return True

        if bool(getattr(message, "audio", False)) and not self._extract_text(message):
            return True

        file_info = getattr(message, "file", None)
        mime_type = str(getattr(file_info, "mime_type", "") or "").lower()
        if mime_type.startswith("audio/"):
            return True

        extension = str(getattr(file_info, "ext", "") or "").lower()
        if extension in {".ogg", ".oga", ".opus", ".mp3", ".m4a", ".wav", ".flac"}:
            return True

        return False

    async def _download_media_bytes(self, message) -> tuple[bytes, str]:
        buffer = io.BytesIO()
        downloaded = await self._client.download_media(message, file=buffer)
        if isinstance(downloaded, bytes) and downloaded:
            audio_bytes = downloaded
        else:
            audio_bytes = buffer.getvalue()
        file_info = getattr(message, "file", None)
        extension = str(getattr(file_info, "ext", "") or "").strip()
        if not extension:
            extension = ".ogg" if bool(getattr(message, "voice", False)) else ".audio"
        if not extension.startswith("."):
            extension = f".{extension}"
        filename = f"voice_note_{getattr(message, 'id', 'message')}{extension}"
        return audio_bytes, filename

    def _process_translation(self, text: str, **kwargs):
        process_text = self._translator.process_text
        try:
            return process_text(text, **kwargs)
        except TypeError as exc:
            if "unexpected keyword argument" not in str(exc):
                raise
            return process_text(text, target_lang=kwargs.get("target_lang"))

    async def _translate_message(self, message, channel_meta, *, realtime=False):
        if self._is_voice_media(message):
            return await self._translate_voice_message(message, channel_meta, realtime=realtime)

        text = self._extract_text(message)
        if not text:
            return None

        translation = await asyncio.to_thread(
            route_bidirectional_translation,
            text,
            user_lang=config.get("target_language", "en"),
            chat_id=channel_meta["id"],
            direction="incoming",
            source_lang="auto",
            target_lang=config.get("target_language"),
            context={
                "chat_id": channel_meta["id"],
                "provider": config.get("translation_provider", "google"),
                "style": config.get("translation_style", "neutral"),
                "domain": config.get("translation_domain", "general"),
                "realtime": realtime,
                "use_memory": True,
                "quality_gate": config.get("translation_quality_gate", False),
                "reference_id": getattr(message, "id", None),
                "translator": self._translator,
                "metadata": {
                    "channel_id": channel_meta["id"],
                    "channel_title": channel_meta["title"],
                    "kind": channel_meta.get("kind", "channel"),
                },
            },
        )
        reason = translation.get("filter_reason")
        if reason in _SKIP_REASONS:
            return None

        translated_text = translation.get("translated") or translation.get("translated_text") or text
        return {
            "id": int(getattr(message, "id", 0)),
            "channel_id": channel_meta["id"],
            "channel_title": channel_meta["title"],
            "username": channel_meta.get("username"),
            "date": message.date.isoformat() if getattr(message, "date", None) else "",
            "original_text": translation.get("original", text),
            "translated_text": translated_text,
            "source_lang": translation.get("source_lang", "auto"),
            "target_lang": translation.get("target_lang", config["target_language"]),
            "was_translated": bool(translation.get("was_translated", False)),
            "filter_reason": reason,
            "detected_lang": translation.get("detected_lang", "auto"),
            "confidence": translation.get("confidence", 0.0),
        }

    async def _translate_voice_message(self, message, channel_meta, *, realtime=False):
        if self._client is None:
            raise RuntimeError("Telegram client is not connected.")

        audio_bytes, filename = await self._download_media_bytes(message)
        if not audio_bytes:
            return None

        try:
            transcription = await asyncio.to_thread(
                speech_service.transcribe_audio,
                audio_bytes,
                filename=filename,
                provider=config.get("speech_stt_provider", "whisper"),
                language=None,
            )
        except Exception as exc:
            logger.exception("Voice note transcription failed")
            return {
                "id": int(getattr(message, "id", 0)),
                "channel_id": channel_meta["id"],
                "channel_title": channel_meta["title"],
                "username": channel_meta.get("username"),
                "date": message.date.isoformat() if getattr(message, "date", None) else "",
                "original_text": "",
                "translated_text": "",
                "source_lang": "auto",
                "target_lang": config.get("target_language", "en"),
                "was_translated": False,
                "filter_reason": f"voice_note_transcription_failed: {exc}",
                "content_kind": "voice_note",
                "media_kind": "audio",
                "audio_filename": filename,
            }

        text = transcription.text.strip()
        if not text:
            return {
                "id": int(getattr(message, "id", 0)),
                "channel_id": channel_meta["id"],
                "channel_title": channel_meta["title"],
                "username": channel_meta.get("username"),
                "date": message.date.isoformat() if getattr(message, "date", None) else "",
                "original_text": "",
                "translated_text": "",
                "source_lang": transcription.language or "auto",
                "target_lang": config.get("target_language", "en"),
                "was_translated": False,
                "filter_reason": "empty_transcription",
                "content_kind": "voice_note",
                "media_kind": "audio",
                "audio_filename": filename,
                "transcription_provider": transcription.provider,
                "transcription_model": transcription.model,
            }

        translation = await asyncio.to_thread(
            route_bidirectional_translation,
            text,
            user_lang=config.get("target_language", "en"),
            chat_id=channel_meta["id"],
            direction="incoming",
            source_lang=transcription.language or "auto",
            target_lang=config.get("target_language"),
            context={
                "chat_id": channel_meta["id"],
                "provider": config.get("translation_provider", "google"),
                "style": config.get("translation_style", "neutral"),
                "domain": config.get("translation_domain", "general"),
                "realtime": realtime,
                "use_memory": True,
                "quality_gate": config.get("translation_quality_gate", False),
                "reference_id": getattr(message, "id", None),
                "translator": self._translator,
                "metadata": {
                    "channel_id": channel_meta["id"],
                    "channel_title": channel_meta["title"],
                    "kind": channel_meta.get("kind", "channel"),
                    "media_kind": "audio",
                    "content_kind": "voice_note",
                    "filename": filename,
                    "transcription_provider": transcription.provider,
                    "transcription_model": transcription.model,
                },
            },
        )
        reason = translation.get("filter_reason")
        if reason in _SKIP_REASONS:
            return None

        translated_text = translation.get("translated") or translation.get("translated_text") or text
        return {
            "id": int(getattr(message, "id", 0)),
            "channel_id": channel_meta["id"],
            "channel_title": channel_meta["title"],
            "username": channel_meta.get("username"),
            "date": message.date.isoformat() if getattr(message, "date", None) else "",
            "original_text": translation.get("original", text),
            "translated_text": translated_text,
            "source_lang": translation.get("source_lang", transcription.language or "auto"),
            "target_lang": translation.get("target_lang", config["target_language"]),
            "was_translated": bool(translation.get("was_translated", False)),
            "filter_reason": reason,
            "content_kind": "voice_note",
            "media_kind": "audio",
            "audio_filename": filename,
            "transcription_provider": transcription.provider,
            "transcription_model": transcription.model,
            "transcribed_text": text,
            "segments": transcription.segments,
            "detected_lang": translation.get("detected_lang", transcription.language or "auto"),
            "confidence": translation.get("confidence", 0.0),
        }

    async def _translate_transcript_line(self, line, source_meta):
        translation = await asyncio.to_thread(
            self._process_translation,
            line.text,
            target_lang=config.get("target_language"),
            conversation_id=source_meta["id"],
            provider=config.get("translation_provider", "google"),
            realtime=False,
            style=config.get("translation_style", "neutral"),
            domain=config.get("translation_domain", "general"),
            reference_id=line.id,
            metadata={
                "source_id": source_meta["id"],
                "source_title": source_meta["title"],
                "kind": source_meta.get("kind", "transcript"),
            },
        )
        reason = translation.get("filter_reason")
        if reason in _SKIP_REASONS:
            return None

        translated_text = translation.get("translated") or line.text
        return {
            "id": int(line.id),
            "channel_id": source_meta["id"],
            "channel_title": source_meta["title"],
            "username": source_meta.get("username"),
            "speaker": line.speaker,
            "timestamp_label": line.timestamp,
            "date": source_meta.get("created_at", ""),
            "original_text": translation.get("original", line.text),
            "translated_text": translated_text,
            "source_lang": translation.get("source_lang", "auto"),
            "target_lang": translation.get("target_lang", config["target_language"]),
            "was_translated": bool(translation.get("was_translated", False)),
            "filter_reason": reason,
        }

    async def get_messages(self, channel_id=None, limit=None, before_id=None):
        channel_id = str(channel_id or self._selected_channel_id or "")
        if not channel_id:
            raise RuntimeError("Select a conversation source before loading messages.")

        channel = self._source_entry(channel_id)
        if channel is None:
            await self.refresh_channels()
            channel = self._source_entry(channel_id)
        if channel is None:
            raise RuntimeError("Conversation source not found.")

        limit = int(limit or config.get("telegram_page_size", 30))
        limit = max(1, min(100, limit))
        offset_id = int(before_id or 0)

        if channel["meta"].get("kind") == SOURCE_KIND_TRANSCRIPT:
            return await self._get_transcript_messages(channel, limit=limit, before_id=offset_id)

        if self._client is None or not self._authorized:
            raise RuntimeError("Connect to Telegram before loading channel messages.")

        batch = []
        seen = 0
        async for message in self._client.iter_messages(
            channel["entity"],
            limit=limit,
            offset_id=offset_id,
        ):
            seen += 1
            record = await self._translate_message(message, channel["meta"])
            if record is not None:
                batch.append(record)

        batch.reverse()
        has_more = seen >= limit
        return batch, has_more, channel["meta"]

    async def _get_transcript_messages(self, channel, limit=None, before_id=None):
        source = channel["source"]
        limit = int(limit or config.get("telegram_page_size", 30))
        limit = max(1, min(100, limit))

        eligible = source.lines
        if before_id:
            eligible = [line for line in eligible if line.id < before_id]

        has_more = len(eligible) > limit
        window = eligible[-limit:]
        batch = []

        for line in window:
            record = await self._translate_transcript_line(line, channel["meta"])
            if record is not None:
                batch.append(record)

        return batch, has_more, channel["meta"]

    # ------------------------------------------------------------------
    # Live events
    # ------------------------------------------------------------------

    async def stream_events(self, channel_id):
        async_gen = redis_manager.subscribe(str(channel_id))
        while True:
            try:
                payload = await asyncio.wait_for(anext(async_gen), timeout=15)
            except asyncio.TimeoutError:
                yield ": ping\n\n"
                continue
            except StopAsyncIteration:
                break
                
            event_name = payload.get("event", "message")
            data = json.dumps(payload, ensure_ascii=False)
            yield f"event: {event_name}\ndata: {data}\n\n"

    async def _broadcast(self, channel_id, payload):
        await redis_manager.publish(str(channel_id), payload)

    def remember_outgoing_message(self, chat_id, message_id) -> None:
        if chat_id is None or message_id is None:
            return

        key = (str(chat_id), int(message_id))
        if len(self._recent_outgoing_message_order) >= self._recent_outgoing_message_order.maxlen:
            old = self._recent_outgoing_message_order.popleft()
            self._recent_outgoing_message_ids.discard(old)

        self._recent_outgoing_message_order.append(key)
        self._recent_outgoing_message_ids.add(key)

    def _is_wrapped_outgoing_message(self, chat_id, message_id) -> bool:
        if chat_id is None or message_id is None:
            return False
        return (str(chat_id), int(message_id)) in self._recent_outgoing_message_ids

    def mark_pending_outgoing_command(self, chat_id, text: str) -> None:
        if chat_id is None or not text:
            return
        self._pending_outgoing_command_keys.add((str(chat_id), text.strip().lower()))

    def clear_pending_outgoing_command(self, chat_id, text: str) -> None:
        if chat_id is None or not text:
            return
        self._pending_outgoing_command_keys.discard((str(chat_id), text.strip().lower()))

    def _is_pending_outgoing_command(self, chat_id, text: str) -> bool:
        if chat_id is None or not text:
            return False
        return (str(chat_id), text.strip().lower()) in self._pending_outgoing_command_keys

    async def _handle_outgoing_event(self, event):
        message = getattr(event, "message", None)
        text = self._extract_text(message)
        if not text:
            return

        chat_id = getattr(event, "chat_id", None)
        if self._is_pending_outgoing_command(chat_id, text):
            return
        message_id = getattr(message, "id", None)
        if self._is_wrapped_outgoing_message(chat_id, message_id):
            self._recent_outgoing_message_ids.discard((str(chat_id), int(message_id)))
            return

        normalized = text.strip().lower()
        if normalized == "/auto_on" and chat_id is not None:
            chat_context_manager.set_auto_translate(chat_id, True)
            return
        if normalized == "/auto_off" and chat_id is not None:
            chat_context_manager.set_auto_translate(chat_id, False)
            return
        if normalized.startswith("/set_lang ") and chat_id is not None:
            _, language = normalized.split(" ", 1)
            chat_context_manager.set_dominant_language(chat_id, language)
            return
        if normalized.startswith("/mode ") and chat_id is not None:
            _, mode = normalized.split(" ", 1)
            chat_context_manager.set_translation_mode(chat_id, mode)
            return
        return

    async def _maybe_send_voice_reply(self, event, record):
        if not bool(config.get("telegram_auto_voice_reply", False)):
            return
        if not record.get("was_translated"):
            return

        message = getattr(event, "message", None)
        if getattr(event, "out", False) or getattr(message, "out", False):
            return

        translated_text = (record.get("translated_text") or "").strip()
        if not translated_text:
            return

        try:
            artifact = await asyncio.to_thread(
                speech_service.speak_text,
                translated_text,
                provider=config.get("speech_tts_provider", "coqui"),
                target_lang=record.get("target_lang") or config.get("target_language", "en"),
                style=config.get("translation_style", "neutral"),
                domain=config.get("translation_domain", "general"),
            )
            audio_buffer = io.BytesIO(artifact.audio_bytes)
            audio_buffer.name = f"translation.{artifact.format}"
            await self._client.send_file(
                getattr(event, "chat_id", None),
                audio_buffer,
                voice_note=True,
                reply_to=getattr(message, "id", None),
            )
        except Exception:
            logger.exception("Voice reply failed")

    async def _handle_event(self, event, event_name):
        channel_id = getattr(event, "chat_id", None)
        if channel_id is None:
            return

        channel = self._channel_cache.get(str(channel_id))
        if channel is None:
            return

        message = getattr(event, "message", None)
        is_voice_note = self._is_voice_media(message)
        record = await self._translate_message(message, channel["meta"], realtime=True)
        if record is None:
            return

        await self._broadcast(str(channel_id), {
            "event": "voice_note" if is_voice_note else event_name,
            "message": record,
        })

        if event_name == "message":
            await self._maybe_send_voice_reply(event, record)

    # ------------------------------------------------------------------
    # Status response
    # ------------------------------------------------------------------

    def status(self):
        selected_context = (
            chat_context_manager.get_context(self._selected_channel_id)
            if self._selected_channel_id
            else {
                "dominant_language": "auto",
                "last_detected_languages": [],
                "translation_mode": "auto",
            }
        )
        return {
            "state": self._state,
            "message": self._message,
            "last_error": self._last_error,
            "connected": self._connected,
            "authorized": self._authorized,
            "api_id": str(config.get("telegram_api_id", "") or ""),
            "api_hash": str(config.get("telegram_api_hash", "") or ""),
            "session_name": str(config.get("telegram_session_name", "telegram_translator") or "telegram_translator"),
            "phone": str(config.get("telegram_phone", "") or ""),
            "target_language": str(config.get("target_language", "en") or "en"),
            "translation_provider": str(config.get("translation_provider", "google") or "google"),
            "translation_style": str(config.get("translation_style", "neutral") or "neutral"),
            "translation_domain": str(config.get("translation_domain", "general") or "general"),
            "translation_router": str(config.get("translation_router", "smart") or "smart"),
            "conversation_memory_size": int(config.get("conversation_memory_size", 12)),
            "translation_quality_gate": bool(config.get("translation_quality_gate", False)),
            "translation_multi_provider": bool(config.get("translation_multi_provider", False)),
            "page_size": int(config.get("telegram_page_size", 30)),
            "billing_plan": str(config.get("billing_plan", "starter") or "starter"),
            "billing_cycle": str(config.get("billing_cycle", "monthly") or "monthly"),
            "billing_currency": str(config.get("billing_currency", "USD") or "USD"),
            "billing_rate_per_million_chars": float(config.get("billing_rate_per_million_chars", 12.0) or 0.0),
            "billing_character_quota": int(config.get("billing_character_quota", 1000000)),
            "billing_api_key_name": str(config.get("billing_api_key_name", "Primary API key") or "Primary API key"),
            "billing_api_key": str(config.get("billing_api_key", "") or ""),
            "rate_limit_per_minute": int(config.get("rate_limit_per_minute", 120)),
            "rate_limit_per_day": int(config.get("rate_limit_per_day", 50000)),
            "speech_stt_provider": str(config.get("speech_stt_provider", "whisper") or "whisper"),
            "speech_tts_provider": str(config.get("speech_tts_provider", "coqui") or "coqui"),
            "whisper_model": str(config.get("whisper_model", "base") or "base"),
            "openai_whisper_model": str(config.get("openai_whisper_model", "whisper-1") or "whisper-1"),
            "coqui_tts_model": str(
                config.get("coqui_tts_model", "tts_models/en/ljspeech/tacotron2-DDC")
                or "tts_models/en/ljspeech/tacotron2-DDC"
            ),
            "coqui_tts_gpu": bool(config.get("coqui_tts_gpu", False)),
            "vosk_model_path": str(config.get("vosk_model_path", "") or ""),
            "telegram_auto_voice_reply": bool(config.get("telegram_auto_voice_reply", False)),
            "channels_count": len(self._channels),
            "sources_count": len(self._channels),
            "selected_channel_id": self._selected_channel_id,
            "selected_source_id": self._selected_channel_id,
            "selected_channel_title": self._selected_channel_title,
            "selected_source_kind": self._selected_channel_kind,
            "channels_loaded": bool(self._channels),
            "chat_dominant_language": selected_context.get("dominant_language", "auto"),
            "chat_translation_mode": selected_context.get("translation_mode", "auto"),
            "chat_last_detected_languages": selected_context.get("last_detected_languages", []),
        }


telegram_bridge = TelegramBridge()
