from __future__ import annotations

import base64
from typing import Any
from unittest import mock
import unittest

from api import ConsensusTranslateRequest, api_translate_consensus, _handle_caption_payload, _handle_live_payload


class ApiSurfaceTests(unittest.IsolatedAsyncioTestCase):
    async def test_translate_consensus_uses_multi_engine(self) -> None:
        request = ConsensusTranslateRequest(
            text="Nĩtwathire hamwe",
            chat_id="chat-1",
            user_lang="sw",
            source_lang="mer",
            target_lang="sw",
            provider="google",
            style="neutral",
            domain="general",
            preferred_providers=["google", "mymemory"],
            metadata={"source": "test"},
        )

        expected = {
            "translation": "Tumeenda pamoja",
            "translated": "Tumeenda pamoja",
            "confidence": 0.97,
            "alternatives": ["Tumeenda pamoja."],
            "provider": "google",
            "source_lang": "mer",
            "target_lang": "sw",
        }

        with mock.patch("api.multi_engine_translate", return_value=expected) as translate_mock:
            result = await api_translate_consensus(request)

        translate_mock.assert_called_once()
        self.assertEqual(result["chat_id"], "chat-1")
        self.assertEqual(result["user_lang"], "sw")
        self.assertEqual(result["translation"], "Tumeenda pamoja")
        self.assertEqual(result["provider"], "google")

    async def test_live_payload_echoes_request_id(self) -> None:
        payload = {
            "id": "live-1",
            "text": "Hello",
            "user_lang": "en",
            "direction": "outgoing",
            "source_lang": "auto",
            "target_lang": "sw",
        }

        expected = {
            "original": "Hello",
            "translated": "Habari",
            "source_lang": "en",
            "target_lang": "sw",
        }

        with mock.patch("api.route_bidirectional_translation", return_value=expected):
            result = await _handle_live_payload(payload)

        self.assertEqual(result["type"], "translation")
        self.assertEqual(result["id"], "live-1")
        self.assertEqual(result["result"]["translated"], "Habari")

    async def test_caption_payload_handles_text(self) -> None:
        payload = {
            "id": "caption-1",
            "text": "Nĩtwathire hamwe",
            "user_lang": "sw",
            "target_lang": "sw",
            "source_lang": "mer",
            "style": "neutral",
            "domain": "general",
        }

        expected = {
            "translation": "Tumeenda pamoja",
            "translated": "Tumeenda pamoja",
            "confidence": 0.91,
            "alternatives": [],
            "provider": "google",
            "source_lang": "mer",
            "target_lang": "sw",
            "intent": {"type": "statement", "emotion": "neutral"},
            "dialect": "imenti",
            "safety": {"safe": True},
        }

        with mock.patch("api.multi_engine_translate", return_value=expected):
            result = await _handle_caption_payload(payload)

        self.assertEqual(result["type"], "caption")
        self.assertEqual(result["kind"], "text")
        self.assertEqual(result["id"], "caption-1")
        self.assertEqual(result["result"]["transcript"], "Nĩtwathire hamwe")
        self.assertEqual(result["result"]["translation"]["translation"], "Tumeenda pamoja")

    async def test_caption_payload_handles_audio(self) -> None:
        audio_bytes = b"fake-audio"
        payload = {
            "id": "caption-audio-1",
            "audio_base64": base64.b64encode(audio_bytes).decode("ascii"),
            "filename": "note.wav",
            "provider": "whisper",
            "language": "mer",
            "user_lang": "sw",
            "target_lang": "sw",
            "chat_id": "chat-audio",
            "style": "neutral",
            "domain": "general",
            "metadata": {"source": "test"},
        }

        async def fake_process_stream(*args: Any, **kwargs: Any):
            yield {
                "sequence": 0,
                "transcript": "Nĩtwathire hamwe",
                "translation": {
                    "translation": "Tumeenda pamoja",
                    "translated": "Tumeenda pamoja",
                    "confidence": 0.94,
                    "alternatives": [],
                    "provider": "google",
                    "source_lang": "mer",
                    "target_lang": "sw",
                },
                "intent": {"type": "statement", "emotion": "neutral"},
                "dialect": "imenti",
                "safety": {"safe": True},
                "transcription": {
                    "text": "Nĩtwathire hamwe",
                    "transcript": "Nĩtwathire hamwe",
                    "provider": "whisper",
                    "language": "mer",
                    "model": "base",
                    "filename": "note.wav",
                },
            }

        with mock.patch("api.caption_engine.process_stream", side_effect=fake_process_stream):
            result = await _handle_caption_payload(payload)

        self.assertEqual(result["type"], "caption")
        self.assertEqual(result["kind"], "audio")
        self.assertEqual(result["id"], "caption-audio-1")
        self.assertEqual(result["result"]["transcript"], "Nĩtwathire hamwe")
        self.assertEqual(result["result"]["translation"]["translation"], "Tumeenda pamoja")
