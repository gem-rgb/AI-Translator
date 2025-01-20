"""Adaptive user language profile for culturally-aware translation."""

from __future__ import annotations

import json
import logging
import re
import threading
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from config import CONFIG_DIR
from translation_runtime import normalize_text, semantic_signature


logger = logging.getLogger(__name__)

PROFILE_DIR = Path(CONFIG_DIR) / "profiles"
_WORD_RE = re.compile(r"[\w']+", re.UNICODE)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _slugify(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", value.strip())
    return cleaned.strip("_") or "profile"


def _extract_phrases(text: str, limit: int = 8) -> list[str]:
    normalized = normalize_text(text)
    if not normalized:
        return []

    phrases = [segment.strip()[:120] for segment in re.split(r"[.!?;:\n]+", normalized) if segment.strip()]
    if not phrases:
        phrases = [normalized[:120]]
    return phrases[:max(1, int(limit))]


@dataclass(slots=True)
class ProfileSnapshot:
    user_id: str
    preferred_tone: str
    common_phrases: list[str]
    domain: str
    translation_memory_size: int
    updated_at: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "user_id": self.user_id,
            "preferred_tone": self.preferred_tone,
            "common_phrases": list(self.common_phrases),
            "domain": self.domain,
            "translation_memory_size": self.translation_memory_size,
            "updated_at": self.updated_at,
        }


class UserLanguageProfile:
    """Track per-user tone, phrase habits, and translation memory."""

    def __init__(self, user_id: str | int, path: Path | None = None):
        self.user_id = str(user_id)
        self.preferred_tone = "neutral"
        self.common_phrases: list[str] = []
        self.domain = "general"
        self.translation_memory: dict[str, dict[str, Any]] = {}
        self.updated_at = _utc_now()

        self._tone_counter: Counter[str] = Counter()
        self._phrase_counter: Counter[str] = Counter()
        self._domain_counter: Counter[str] = Counter()
        self._lock = threading.RLock()
        self._path = path or PROFILE_DIR / f"{_slugify(self.user_id)}.json"
        self._persistence_enabled = True
        self._load()

    def _load(self) -> None:
        if not self._path.exists():
            return

        try:
            with self._path.open("r", encoding="utf-8") as handle:
                payload = json.load(handle)
        except (OSError, json.JSONDecodeError) as exc:
            logger.debug("Skipping user profile load for %s: %s", self.user_id, exc)
            return

        if not isinstance(payload, dict):
            return

        self.preferred_tone = str(payload.get("preferred_tone", "neutral") or "neutral")
        self.common_phrases = [str(item) for item in payload.get("common_phrases", []) if item]
        self.domain = str(payload.get("domain", "general") or "general")
        self.translation_memory = {
            str(key): dict(value)
            for key, value in dict(payload.get("translation_memory", {})).items()
            if isinstance(value, dict)
        }
        self.updated_at = str(payload.get("updated_at", self.updated_at) or self.updated_at)
        self._tone_counter = Counter({str(key): int(value) for key, value in dict(payload.get("tone_counts", {})).items()})
        self._phrase_counter = Counter({str(key): int(value) for key, value in dict(payload.get("phrase_counts", {})).items()})
        self._domain_counter = Counter({str(key): int(value) for key, value in dict(payload.get("domain_counts", {})).items()})

    def _save_locked(self) -> None:
        if not self._persistence_enabled:
            return

        payload = {
            "user_id": self.user_id,
            "preferred_tone": self.preferred_tone,
            "common_phrases": list(self.common_phrases),
            "domain": self.domain,
            "translation_memory": self.translation_memory,
            "tone_counts": dict(self._tone_counter),
            "phrase_counts": dict(self._phrase_counter),
            "domain_counts": dict(self._domain_counter),
            "updated_at": self.updated_at,
        }

        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            tmp_path = self._path.with_suffix(".tmp")
            with tmp_path.open("w", encoding="utf-8") as handle:
                json.dump(payload, handle, indent=2, ensure_ascii=False)
            tmp_path.replace(self._path)
        except OSError as exc:
            self._persistence_enabled = False
            logger.debug("User profile persistence disabled for %s: %s", self.user_id, exc)

    def _refresh_from_counters(self) -> None:
        if self._tone_counter:
            self.preferred_tone = self._tone_counter.most_common(1)[0][0]
        if self._domain_counter:
            self.domain = self._domain_counter.most_common(1)[0][0]
        self.common_phrases = [item for item, _count in self._phrase_counter.most_common(20)]

    def remember_translation(
        self,
        source_text: str,
        translated_text: str,
        *,
        confidence: float = 0.0,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        normalized_source = normalize_text(source_text)
        normalized_translation = normalize_text(translated_text)
        if not normalized_source or not normalized_translation:
            return {}

        memory_key = semantic_signature(normalized_source)
        now = _utc_now()

        with self._lock:
            entry = self.translation_memory.setdefault(
                memory_key,
                {
                    "source_text": normalized_source,
                    "translated_text": normalized_translation,
                    "alternatives": [],
                    "count": 0,
                    "confidence": 0.0,
                    "metadata": {},
                    "updated_at": now,
                },
            )

            if entry["translated_text"] != normalized_translation and normalized_translation not in entry["alternatives"]:
                entry["alternatives"].append(normalized_translation)
            entry["source_text"] = normalized_source
            entry["translated_text"] = normalized_translation
            entry["count"] = int(entry.get("count", 0)) + 1
            entry["confidence"] = max(float(entry.get("confidence", 0.0) or 0.0), float(confidence or 0.0))
            if metadata:
                entry["metadata"] = {**dict(entry.get("metadata", {})), **metadata}
            entry["updated_at"] = now
            self.updated_at = now
            self._save_locked()
            return dict(entry)

    def observe_usage(
        self,
        source_text: str,
        *,
        translated_text: str | None = None,
        tone: str | None = None,
        domain: str | None = None,
        intent: dict[str, Any] | None = None,
        dialect: str | None = None,
        confidence: float = 0.0,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        normalized_source = normalize_text(source_text)
        if not normalized_source:
            return self.snapshot().to_dict()

        derived_tone = tone
        if not derived_tone and isinstance(intent, dict):
            derived_tone = str(intent.get("emotion") or "").strip().lower() or None

        derived_domain = domain
        if not derived_domain and metadata:
            derived_domain = str(metadata.get("domain") or "").strip().lower() or None

        with self._lock:
            for phrase in _extract_phrases(normalized_source):
                self._phrase_counter[phrase] += 1

            if derived_tone:
                self._tone_counter[derived_tone] += 1
            if derived_domain:
                self._domain_counter[derived_domain] += 1

            if translated_text:
                self.remember_translation(
                    normalized_source,
                    translated_text,
                    confidence=confidence,
                    metadata={
                        **(metadata or {}),
                        "tone": derived_tone or self.preferred_tone,
                        "domain": derived_domain or self.domain,
                        "dialect": dialect or "unknown",
                    },
                )

            self._refresh_from_counters()
            self.updated_at = _utc_now()
            self._save_locked()
            return self.snapshot().to_dict()

    def apply_to_context(self, context: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = dict(context or {})
        payload.setdefault("style", self.preferred_tone)
        payload.setdefault("domain", self.domain)
        payload["user_id"] = self.user_id
        payload["preferred_tone"] = self.preferred_tone
        payload["common_phrases"] = list(self.common_phrases)
        payload["translation_memory"] = dict(self.translation_memory)
        return payload

    def snapshot(self) -> ProfileSnapshot:
        with self._lock:
            return ProfileSnapshot(
                user_id=self.user_id,
                preferred_tone=self.preferred_tone,
                common_phrases=list(self.common_phrases),
                domain=self.domain,
                translation_memory_size=len(self.translation_memory),
                updated_at=self.updated_at,
            )


__all__ = ["UserLanguageProfile", "ProfileSnapshot"]
