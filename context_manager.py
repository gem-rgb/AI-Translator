"""Per-chat context tracking for bidirectional translation decisions."""

from __future__ import annotations

import json
import logging
import threading
from collections import Counter, deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from config import CONFIG_DIR
from db_manager import db_manager

logger = logging.getLogger(__name__)

CONTEXT_FILE = Path(CONFIG_DIR) / "chat_context.json"
_VALID_MODES = {"auto", "manual", "always"}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _normalize_lang(value: str | None) -> str:
    if not value:
        return ""
    return value.strip().lower().replace("_", "-")


@dataclass(slots=True)
class ChatContext:
    chat_id: str
    dominant_language: str = "auto"
    last_detected_languages: list[str] = field(default_factory=list)
    translation_mode: str = "auto"
    auto_translate: bool = True
    tone: str = "neutral"
    recent_terms: list[str] = field(default_factory=list)
    language_counts: dict[str, int] = field(default_factory=dict)
    message_count: int = 0
    updated_at: str = field(default_factory=_utc_now)

    def to_dict(self) -> dict[str, Any]:
        return {
            "chat_id": self.chat_id,
            "dominant_language": self.dominant_language,
            "last_detected_languages": list(self.last_detected_languages),
            "translation_mode": self.translation_mode,
            "auto_translate": self.auto_translate,
            "tone": self.tone,
            "recent_terms": list(self.recent_terms),
            "language_counts": dict(self.language_counts),
            "message_count": self.message_count,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, chat_id: str, payload: dict[str, Any]) -> "ChatContext":
        return cls(
            chat_id=str(chat_id),
            dominant_language=str(payload.get("dominant_language", "auto") or "auto"),
            last_detected_languages=[str(item) for item in payload.get("last_detected_languages", []) if item],
            translation_mode=str(payload.get("translation_mode", "auto") or "auto"),
            auto_translate=bool(payload.get("auto_translate", True)),
            tone=str(payload.get("tone", "neutral") or "neutral"),
            recent_terms=[str(item) for item in payload.get("recent_terms", []) if item],
            language_counts={str(key): int(value) for key, value in dict(payload.get("language_counts", {})).items()},
            message_count=int(payload.get("message_count", 0) or 0),
            updated_at=str(payload.get("updated_at", _utc_now()) or _utc_now()),
        )


class ChatContextManager:
    """Track per-chat dominant languages and translation mode."""

    def __init__(self, path: Path | None = None, history_size: int = 16):
        self._path = path or CONTEXT_FILE
        self._history_size = max(4, int(history_size))
        self._lock = threading.RLock()
        self._contexts: dict[str, ChatContext] = {}
        self._persistence_enabled = True
        self._load()

    def _load(self) -> None:
        raw = db_manager.get_all_contexts()
        if not raw and self._path.exists():
            # Fallback to load from legacy JSON file if DB is empty but file exists
            try:
                with self._path.open("r", encoding="utf-8") as handle:
                    raw = json.load(handle)
            except (OSError, json.JSONDecodeError) as exc:
                logger.debug("Skipping legacy chat context load: %s", exc)

        if not isinstance(raw, dict):
            return

        for chat_id, payload in raw.items():
            if isinstance(payload, dict):
                self._contexts[str(chat_id)] = ChatContext.from_dict(str(chat_id), payload)

    def _save_locked(self) -> None:
        if not self._persistence_enabled:
            return

        payload = {chat_id: context.to_dict() for chat_id, context in self._contexts.items()}

        for chat_id, context in self._contexts.items():
            db_manager.upsert_context(chat_id, context.to_dict())

        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            tmp_path = self._path.with_suffix(".tmp")
            with tmp_path.open("w", encoding="utf-8") as handle:
                json.dump(payload, handle, indent=2, ensure_ascii=False)
            tmp_path.replace(self._path)
        except OSError as exc:
            self._persistence_enabled = False
            logger.debug("Legacy JSON chat context persistence disabled: %s", exc)

    def _get_or_create_locked(self, chat_id: str) -> ChatContext:
        chat_key = str(chat_id)
        context = self._contexts.get(chat_key)
        if context is None:
            context = ChatContext(chat_id=chat_key)
            self._contexts[chat_key] = context
        return context

    def get_context(self, chat_id: str | int) -> dict[str, Any]:
        chat_key = str(chat_id)
        with self._lock:
            context = self._contexts.get(chat_key)
            if context is None:
                context = ChatContext(chat_id=chat_key)
            return context.to_dict()

    def observe_language(
        self,
        chat_id: str | int,
        detected_language: str,
        *,
        direction: str = "incoming",
        confidence: float = 0.0,
    ) -> dict[str, Any]:
        chat_key = str(chat_id)
        normalized_language = _normalize_lang(detected_language) or "unknown"
        normalized_direction = direction if direction in {"incoming", "outgoing"} else "incoming"

        with self._lock:
            context = self._get_or_create_locked(chat_key)
            history = deque(context.last_detected_languages, maxlen=self._history_size)
            history.append(normalized_language)
            context.last_detected_languages = list(history)
            context.message_count += 1
            context.updated_at = _utc_now()

            if normalized_language not in {"unknown", "auto"} and normalized_direction == "incoming":
                counts = Counter(context.language_counts)
                counts[normalized_language] += 1
                context.language_counts = dict(counts)
                context.dominant_language = counts.most_common(1)[0][0]

            if (
                confidence
                and confidence > 0.95
                and normalized_direction == "incoming"
                and context.dominant_language == "auto"
                and normalized_language not in {"unknown", "auto"}
            ):
                context.dominant_language = normalized_language

            self._save_locked()
            return context.to_dict()

    def set_translation_mode(self, chat_id: str | int, mode: str) -> dict[str, Any]:
        chat_key = str(chat_id)
        normalized_mode = mode if mode in _VALID_MODES else "auto"
        with self._lock:
            context = self._get_or_create_locked(chat_key)
            context.translation_mode = normalized_mode
            context.auto_translate = normalized_mode != "manual"
            context.updated_at = _utc_now()
            self._save_locked()
            return context.to_dict()

    def set_auto_translate(self, chat_id: str | int, enabled: bool) -> dict[str, Any]:
        return self.set_translation_mode(chat_id, "auto" if enabled else "manual")

    def set_dominant_language(self, chat_id: str | int, language: str) -> dict[str, Any]:
        chat_key = str(chat_id)
        normalized_language = _normalize_lang(language) or "auto"
        with self._lock:
            context = self._get_or_create_locked(chat_key)
            context.dominant_language = normalized_language
            if normalized_language not in {"auto", "unknown"}:
                context.language_counts[normalized_language] = context.language_counts.get(normalized_language, 0) + 1
            context.updated_at = _utc_now()
            self._save_locked()
            return context.to_dict()

    def resolve_language(self, chat_id: str | int, fallback: str | None = None) -> str:
        with self._lock:
            context = self._get_or_create_locked(str(chat_id))
            if context.dominant_language and context.dominant_language != "auto":
                return context.dominant_language
        return _normalize_lang(fallback) or "auto"

    def should_translate(
        self,
        chat_id: str | int,
        detected_language: str,
        user_lang: str,
        message: str = "",
        direction: str = "incoming",
    ) -> bool:
        with self._lock:
            context = self._get_or_create_locked(str(chat_id))
            if context.translation_mode == "manual":
                return False
            if context.translation_mode == "always":
                return True

        if message:
            import re
            compact = re.sub(r"\s+", " ", message).strip()
            # Skip pure numbers, URLs, paths or symbols
            if re.match(r"^\d+([.,:/-]\d+)*%?$", compact):
                return False
            if re.match(r"^(https?://|www\.)\S+$", compact, re.IGNORECASE):
                return False
            if re.match(r"^[^\w\s]+$", compact, re.UNICODE):
                return False

        language = _normalize_lang(detected_language)
        expected = _normalize_lang(user_lang)
        if not language or language == "unknown":
            return True
        return language != expected

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {chat_id: context.to_dict() for chat_id, context in self._contexts.items()}


chat_context_manager = ChatContextManager()
