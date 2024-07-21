"""Speech-to-text and text-to-speech helpers with optional backends."""

from __future__ import annotations

import io
import json
import logging
import os
import tempfile
import time
import wave
from collections import defaultdict, deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from config import config
from translation_runtime import module_available, normalize_provider_name, normalize_text


logger = logging.getLogger(__name__)


@dataclass(slots=True)
class SpeechTranscriptionResult:
    text: str
    provider: str
    language: str | None = None
    model: str | None = None
    filename: str | None = None
    segments: list[dict[str, Any]] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "transcript": self.text,
            "provider": self.provider,
            "language": self.language,
            "model": self.model,
            "filename": self.filename,
            "segments": self.segments,
            "metadata": self.metadata,
        }


@dataclass(slots=True)
class SpeechArtifact:
    audio_bytes: bytes
    mime_type: str
    format: str
    provider: str
    text: str
    language: str | None = None
    filename: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "mime_type": self.mime_type,
            "format": self.format,
            "provider": self.provider,
            "text": self.text,
            "language": self.language,
            "filename": self.filename,
            "metadata": self.metadata,
        }


class SpeechMetrics:
    def __init__(self) -> None:
        self._lock = None
        self._started_at = time.monotonic()
        self._totals = defaultdict(int)
        self._provider_stats: dict[str, dict[str, Any]] = {}
        self._kind_counts = defaultdict(int)
        self._recent_events: deque[dict[str, Any]] = deque(maxlen=100)

        import threading

        self._lock = threading.Lock()

    def record(
        self,
        provider: str,
        *,
        success: bool,
        latency_ms: float,
        kind: str,
        requested_provider: str | None = None,
    ) -> None:
        provider_name = normalize_provider_name(provider) or "unknown"
        latency_value = float(latency_ms or 0.0)

        with self._lock:
            self._totals["requests"] += 1
            self._totals["successes"] += int(success)
            self._totals["failures"] += int(not success)
            self._totals[f"{kind}_requests"] += 1
            self._kind_counts[kind] += 1

            stats = self._provider_stats.setdefault(
                provider_name,
                {
                    "requests": 0,
                    "successes": 0,
                    "failures": 0,
                    "latencies": [],
                },
            )
            stats["requests"] += 1
            stats["successes"] += int(success)
            stats["failures"] += int(not success)
            stats["latencies"].append(latency_value)

            self._recent_events.append(
                {
                    "provider": provider_name,
                    "requested_provider": requested_provider,
                    "success": success,
                    "latency_ms": round(latency_value, 3),
                    "kind": kind,
                    "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                }
            )

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            providers = {}
            for provider_name, stats in self._provider_stats.items():
                latencies = list(stats["latencies"])
                providers[provider_name] = {
                    "requests": stats["requests"],
                    "successes": stats["successes"],
                    "failures": stats["failures"],
                    "avg_latency_ms": round(sum(latencies) / len(latencies), 3) if latencies else 0.0,
                }

            return {
                "uptime_seconds": round(time.monotonic() - self._started_at, 3),
                "totals": dict(self._totals),
                "providers": providers,
                "kinds": dict(self._kind_counts),
                "recent_events": list(self._recent_events),
            }


class SpeechService:
    """Optional STT and TTS backends with graceful fallbacks."""

    def __init__(self) -> None:
        self._whisper_models: dict[str, Any] = {}
        self._vosk_models: dict[str, Any] = {}
        self._coqui_models: dict[str, Any] = {}
        self._metrics = SpeechMetrics()

    def available_providers(self) -> dict[str, list[dict[str, Any]]]:
        return {
            "stt": [
                {
                    "name": "whisper",
                    "kind": "local",
                    "available": module_available("whisper"),
                    "description": "Local Whisper transcription",
                },
                {
                    "name": "openai-whisper",
                    "kind": "api",
                    "available": module_available("openai")
                    and bool(config.get("openai_api_key") or os.getenv("OPENAI_API_KEY")),
                    "description": "OpenAI Whisper transcription API",
                },
                {
                    "name": "vosk",
                    "kind": "offline",
                    "available": module_available("vosk")
                    and bool(config.get("vosk_model_path") or os.getenv("VOSK_MODEL_PATH")),
                    "description": "Offline Vosk transcription",
                },
            ],
            "tts": [
                {
                    "name": "coqui",
                    "kind": "offline",
                    "available": module_available("TTS"),
                    "description": "Offline Coqui TTS",
                },
                {
                    "name": "google",
                    "kind": "remote",
                    "available": module_available("gtts"),
                    "description": "Google TTS via gTTS",
                },
            ],
        }

    def metrics_snapshot(self) -> dict[str, Any]:
        return self._metrics.snapshot()

    def transcribe_audio(
        self,
        audio_bytes: bytes,
        *,
        filename: str | None = None,
        provider: str | None = None,
        language: str | None = None,
    ) -> SpeechTranscriptionResult:
        requested = normalize_provider_name(provider or config.get("speech_stt_provider", "whisper"))
        chain = self._stt_chain(requested)

        last_error: Exception | None = None
        for candidate in chain:
            start = time.perf_counter()
            try:
                result = self._transcribe_with_provider(
                    candidate,
                    audio_bytes,
                    filename=filename,
                    language=language,
                )
                self._metrics.record(
                    candidate,
                    success=True,
                    latency_ms=(time.perf_counter() - start) * 1000,
                    kind="stt",
                    requested_provider=requested or None,
                )
                return result
            except Exception as exc:
                last_error = exc
                self._metrics.record(
                    candidate,
                    success=False,
                    latency_ms=(time.perf_counter() - start) * 1000,
                    kind="stt",
                    requested_provider=requested or None,
                )
                logger.debug("STT provider %s failed: %s", candidate, exc)
                if provider and requested and requested != "auto":
                    break

        raise RuntimeError(f"Speech transcription failed: {last_error}") from last_error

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
        requested = normalize_provider_name(provider or config.get("speech_tts_provider", "coqui"))
        chain = self._tts_chain(requested)

        last_error: Exception | None = None
        for candidate in chain:
            start = time.perf_counter()
            try:
                result = self._speak_with_provider(
                    candidate,
                    text,
                    target_lang=target_lang,
                    voice=voice,
                    style=style,
                    domain=domain,
                )
                self._metrics.record(
                    candidate,
                    success=True,
                    latency_ms=(time.perf_counter() - start) * 1000,
                    kind="tts",
                    requested_provider=requested or None,
                )
                return result
            except Exception as exc:
                last_error = exc
                self._metrics.record(
                    candidate,
                    success=False,
                    latency_ms=(time.perf_counter() - start) * 1000,
                    kind="tts",
                    requested_provider=requested or None,
                )
                logger.debug("TTS provider %s failed: %s", candidate, exc)
                if provider and requested and requested != "auto":
                    break

        raise RuntimeError(f"Speech synthesis failed: {last_error}") from last_error

    def _stt_chain(self, requested: str) -> list[str]:
        preferred = requested or normalize_provider_name(config.get("speech_stt_provider", "whisper")) or "whisper"
        if preferred == "auto":
            preferred = normalize_provider_name(config.get("speech_stt_provider", "whisper")) or "whisper"

        chain = [preferred] if preferred else []
        for fallback in ("whisper", "openai-whisper", "vosk"):
            if fallback not in chain:
                chain.append(fallback)
        return chain or ["whisper", "vosk"]

    def _tts_chain(self, requested: str) -> list[str]:
        preferred = requested or normalize_provider_name(config.get("speech_tts_provider", "coqui")) or "coqui"
        if preferred == "auto":
            preferred = normalize_provider_name(config.get("speech_tts_provider", "coqui")) or "coqui"

        chain = [preferred] if preferred else []
        for fallback in ("coqui", "google"):
            if fallback not in chain:
                chain.append(fallback)
        return chain or ["coqui", "google"]

    def _transcribe_with_provider(
        self,
        provider: str,
        audio_bytes: bytes,
        *,
        filename: str | None,
        language: str | None,
    ) -> SpeechTranscriptionResult:
        provider_name = normalize_provider_name(provider)
        if provider_name == "whisper":
            return self._transcribe_with_whisper(audio_bytes, filename=filename, language=language)
        if provider_name == "openai-whisper":
            return self._transcribe_with_openai_whisper(audio_bytes, filename=filename, language=language)
        if provider_name == "vosk":
            return self._transcribe_with_vosk(audio_bytes, filename=filename, language=language)
        raise RuntimeError(f"Unsupported STT provider: {provider_name}")

    def _speak_with_provider(
        self,
        provider: str,
        text: str,
        *,
        target_lang: str | None,
        voice: str | None,
        style: str | None,
        domain: str | None,
    ) -> SpeechArtifact:
        provider_name = normalize_provider_name(provider)
        if provider_name == "google":
            return self._speak_with_google(text, target_lang=target_lang)
        if provider_name == "coqui":
            return self._speak_with_coqui(
                text,
                target_lang=target_lang,
                voice=voice,
                style=style,
                domain=domain,
            )
        raise RuntimeError(f"Unsupported TTS provider: {provider_name}")

    def _transcribe_with_whisper(
        self,
        audio_bytes: bytes,
        *,
        filename: str | None,
        language: str | None,
    ) -> SpeechTranscriptionResult:
        try:
            import whisper
        except Exception as exc:
            raise RuntimeError("Whisper local transcription requires the 'whisper' package.") from exc

        model_name = str(config.get("whisper_model", "base"))
        model = self._whisper_models.get(model_name)
        if model is None:
            model = whisper.load_model(model_name)
            self._whisper_models[model_name] = model

        suffix = Path(filename or "voice_note.wav").suffix or ".wav"
        temp_path = None
        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as temp_file:
                temp_file.write(audio_bytes)
                temp_path = temp_file.name

            result = model.transcribe(temp_path, language=language or None, fp16=False)
            segments = list(result.get("segments", []))
            text = normalize_text(result.get("text", ""))
            return SpeechTranscriptionResult(
                text=text,
                provider="whisper",
                language=result.get("language") or language,
                model=model_name,
                filename=filename,
                segments=segments,
                metadata={"backend": "local"},
            )
        finally:
            if temp_path:
                Path(temp_path).unlink(missing_ok=True)

    def _transcribe_with_openai_whisper(
        self,
        audio_bytes: bytes,
        *,
        filename: str | None,
        language: str | None,
    ) -> SpeechTranscriptionResult:
        api_key = config.get("openai_api_key") or os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise RuntimeError("OpenAI Whisper transcription requires an API key.")

        try:
            from openai import OpenAI
        except Exception as exc:
            raise RuntimeError("OpenAI transcription requires the 'openai' package.") from exc

        client = OpenAI(api_key=api_key)
        model_name = str(config.get("openai_whisper_model", "whisper-1"))
        suffix = Path(filename or "voice_note.wav").suffix or ".wav"
        temp_path = None
        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as temp_file:
                temp_file.write(audio_bytes)
                temp_path = temp_file.name

            with open(temp_path, "rb") as file_handle:
                response = client.audio.transcriptions.create(
                    model=model_name,
                    file=file_handle,
                    language=language or None,
                )

            text = normalize_text(getattr(response, "text", "") or str(response))
            return SpeechTranscriptionResult(
                text=text,
                provider="openai-whisper",
                language=language,
                model=model_name,
                filename=filename,
                metadata={"backend": "api"},
            )
        finally:
            if temp_path:
                Path(temp_path).unlink(missing_ok=True)

    def _transcribe_with_vosk(
        self,
        audio_bytes: bytes,
        *,
        filename: str | None,
        language: str | None,
    ) -> SpeechTranscriptionResult:
        try:
            import vosk
        except Exception as exc:
            raise RuntimeError("Vosk transcription requires the 'vosk' package.") from exc

        model_path_raw = config.get("vosk_model_path") or os.getenv("VOSK_MODEL_PATH")
        if not model_path_raw:
            raise RuntimeError("Vosk transcription requires a configured model path.")

        model_path = Path(str(model_path_raw)).expanduser()
        if not model_path.exists():
            raise RuntimeError(f"Vosk model path does not exist: {model_path}")

        model = self._vosk_models.get(str(model_path))
        if model is None:
            model = vosk.Model(str(model_path))
            self._vosk_models[str(model_path)] = model

        with wave.open(io.BytesIO(audio_bytes), "rb") as wav_file:
            recognizer = vosk.KaldiRecognizer(model, wav_file.getframerate())
            recognizer.SetWords(True)
            segments: list[dict[str, Any]] = []

            while True:
                data = wav_file.readframes(4000)
                if not data:
                    break
                if recognizer.AcceptWaveform(data):
                    try:
                        payload = json.loads(recognizer.Result())
                    except json.JSONDecodeError:
                        payload = {}
                    if payload.get("text"):
                        segments.append(payload)

            try:
                final_payload = json.loads(recognizer.FinalResult())
            except json.JSONDecodeError:
                final_payload = {}
            if final_payload.get("text"):
                segments.append(final_payload)

        text = normalize_text(" ".join(segment.get("text", "") for segment in segments))
        return SpeechTranscriptionResult(
            text=text,
            provider="vosk",
            language=language,
            model=str(model_path),
            filename=filename,
            segments=segments,
            metadata={"backend": "offline"},
        )

    def _speak_with_google(
        self,
        text: str,
        *,
        target_lang: str | None,
    ) -> SpeechArtifact:
        try:
            from gtts import gTTS
        except Exception as exc:
            raise RuntimeError("Google TTS requires the 'gtts' package.") from exc

        lang = normalize_text(target_lang or config.get("target_language", "en")) or "en"
        tts = gTTS(text=normalize_text(text), lang=lang)
        buffer = io.BytesIO()
        tts.write_to_fp(buffer)
        return SpeechArtifact(
            audio_bytes=buffer.getvalue(),
            mime_type="audio/mpeg",
            format="mp3",
            provider="google",
            text=normalize_text(text),
            language=lang,
            metadata={"backend": "gtts"},
        )

    def _speak_with_coqui(
        self,
        text: str,
        *,
        target_lang: str | None,
        voice: str | None,
        style: str | None,
        domain: str | None,
    ) -> SpeechArtifact:
        try:
            from TTS.api import TTS
        except Exception as exc:
            raise RuntimeError("Coqui TTS requires the 'TTS' package.") from exc

        model_name = str(config.get("coqui_tts_model", "tts_models/en/ljspeech/tacotron2-DDC"))
        tts = self._coqui_models.get(model_name)
        if tts is None:
            tts = TTS(model_name=model_name, progress_bar=False, gpu=bool(config.get("coqui_tts_gpu", False)))
            self._coqui_models[model_name] = tts

        temp_path = None
        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix=".wav") as temp_file:
                temp_path = temp_file.name

            tts.tts_to_file(text=normalize_text(text), file_path=temp_path)
            audio_bytes = Path(temp_path).read_bytes()
            return SpeechArtifact(
                audio_bytes=audio_bytes,
                mime_type="audio/wav",
                format="wav",
                provider="coqui",
                text=normalize_text(text),
                language=target_lang,
                metadata={
                    "model": model_name,
                    "voice": voice,
                    "style": style,
                    "domain": domain,
                },
            )
        finally:
            if temp_path:
                Path(temp_path).unlink(missing_ok=True)


speech_service = SpeechService()
