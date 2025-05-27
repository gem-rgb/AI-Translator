from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace
import unittest
from unittest import mock

import telegram_bridge
from conversation_sources import build_imported_transcript


class FakeSourceStore:
    def __init__(self) -> None:
        self.saved_sources = None

    def save(self, sources) -> None:
        self.saved_sources = dict(sources)


class TelegramBridgeTranscriptTests(unittest.IsolatedAsyncioTestCase):
    def _make_bridge(self) -> telegram_bridge.TelegramBridge:
        bridge = telegram_bridge.TelegramBridge()
        bridge._imported_sources = {}
        bridge._source_store = FakeSourceStore()
        bridge._refresh_source_catalog()
        return bridge

    async def test_import_transcript_persists_and_selects_source(self) -> None:
        bridge = self._make_bridge()

        with mock.patch.object(telegram_bridge.config, "set") as set_mock:
            result = await bridge.import_transcript(
                "Interview notes",
                "Amina: Hello\nOmar: Welcome",
            )

        source_id = result["source"]["id"]
        self.assertEqual(result["source"]["kind"], "transcript")
        self.assertEqual(result["status"]["selected_source_id"], source_id)
        self.assertEqual(result["status"]["selected_source_kind"], "transcript")
        self.assertIsNotNone(bridge._source_store.saved_sources)
        self.assertIn(source_id, bridge._source_store.saved_sources)
        set_mock.assert_any_call("selected_source_id", source_id)
        set_mock.assert_any_call("telegram_selected_channel", source_id)

    async def test_get_messages_returns_transcript_metadata(self) -> None:
        bridge = self._make_bridge()
        source = build_imported_transcript(
            "Team notes",
            "[09:31] Amina: Hello there\n[09:32] Omar: Good morning",
        )
        bridge._imported_sources = {source.id: source}
        bridge._refresh_source_catalog()
        await bridge.select_channel(source.id, persist=False)

        def fake_process_text(text, target_lang=None):
            return {
                "original": text,
                "translated": text,
                "source_lang": "en",
                "target_lang": target_lang or "en",
                "was_translated": False,
                "filter_reason": None,
            }

        with mock.patch.object(bridge._translator, "process_text", side_effect=fake_process_text):
            messages, has_more, channel = await bridge.get_messages(channel_id=source.id, limit=10)

        self.assertFalse(has_more)
        self.assertEqual(channel["kind"], "transcript")
        self.assertEqual(messages[0]["channel_id"], source.id)
        self.assertEqual(messages[0]["speaker"], "Amina")
        self.assertEqual(messages[0]["timestamp_label"], "09:31")
        self.assertEqual(messages[0]["date"], source.created_at)
        self.assertEqual(messages[1]["speaker"], "Omar")
        self.assertEqual(messages[1]["translated_text"], "Good morning")
        self.assertEqual(bridge.status()["selected_source_kind"], "transcript")

    async def test_translate_voice_message_records_audio_metadata(self) -> None:
        bridge = self._make_bridge()
        bridge._client = mock.Mock()
        bridge._client.download_media = mock.AsyncMock(return_value=b"voice-bytes")
        message = SimpleNamespace(
            id=42,
            date=datetime(2025, 1, 1, 12, 0, 0),
            voice=True,
            audio=False,
            raw_text="",
            message="",
            text="",
            file=SimpleNamespace(mime_type="audio/ogg", ext=".ogg"),
        )
        channel_meta = {"id": "channel-voice", "title": "Voice Channel", "username": "voice", "kind": "channel"}

        transcription = SimpleNamespace(
            text="Hola mundo",
            provider="whisper",
            language="es",
            model="base",
            segments=[{"start": 0.0, "end": 1.2}],
        )
        translation = {
            "original": "Hola mundo",
            "translated": "Hello world",
            "source_lang": "es",
            "target_lang": "en",
            "was_translated": True,
            "filter_reason": None,
        }

        with mock.patch.object(telegram_bridge.speech_service, "transcribe_audio", return_value=transcription), mock.patch.object(
            bridge._translator,
            "process_text",
            return_value=translation,
        ):
            record = await bridge._translate_voice_message(message, channel_meta)

        self.assertIsNotNone(record)
        self.assertEqual(record["content_kind"], "voice_note")
        self.assertEqual(record["media_kind"], "audio")
        self.assertEqual(record["audio_filename"], "voice_note_42.ogg")
        self.assertEqual(record["transcribed_text"], "Hola mundo")
        self.assertEqual(record["transcription_provider"], "whisper")
        self.assertEqual(record["transcription_model"], "base")
        self.assertEqual(record["source_lang"], "es")
        self.assertEqual(record["translated_text"], "Hello world")
        bridge._client.download_media.assert_awaited_once()

    async def test_handle_event_emits_voice_note_events(self) -> None:
        bridge = self._make_bridge()
        channel_meta = {"id": "channel-voice", "title": "Voice Channel", "username": "voice", "kind": "channel"}
        bridge._channel_cache = {"123": {"meta": channel_meta}}
        queue = bridge.subscribe("123")
        bridge._translate_message = mock.AsyncMock(
            return_value={
                "id": 99,
                "channel_id": "123",
                "channel_title": "Voice Channel",
                "username": "voice",
                "date": "2025-01-01T12:00:00",
                "original_text": "Hola mundo",
                "translated_text": "Hello world",
                "source_lang": "es",
                "target_lang": "en",
                "was_translated": True,
                "filter_reason": None,
                "content_kind": "voice_note",
                "media_kind": "audio",
            }
        )

        event = SimpleNamespace(
            chat_id=123,
            message=SimpleNamespace(
                id=99,
                voice=True,
                audio=False,
                raw_text="",
                message="",
                text="",
                file=SimpleNamespace(mime_type="audio/ogg", ext=".ogg"),
            ),
            out=False,
        )

        try:
            await bridge._handle_event(event, "message")
            payload = queue.get_nowait()
        finally:
            bridge.unsubscribe(queue)

        self.assertEqual(payload["event"], "voice_note")
        self.assertEqual(payload["message"]["content_kind"], "voice_note")


if __name__ == "__main__":
    unittest.main()
