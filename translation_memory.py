"""Fuzzy translation memory for reusable source/target pairs."""

from __future__ import annotations

import json
import logging
import re
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from config import CONFIG_DIR
from translation_runtime import normalize_text, semantic_signature


logger = logging.getLogger(__name__)

MEMORY_FILE = Path(CONFIG_DIR) / "translation_memory.json"
_WORD_RE = re.compile(r"[\w']+", re.UNICODE)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _normalize_lang(value: str | None) -> str:
    return (value or "").strip().lower().replace("_", "-")


def _token_set(value: str) -> set[str]:
    return {token for token in _WORD_RE.findall(normalize_text(value).lower()) if token}


@dataclass(slots=True)
class TranslationMemoryEntry:
    source_text: str
    translated_text: str
    source_lang: str
    target_lang: str
    dialect: str = "unknown"
    style: str = "neutral"
    domain: str = "general"
    confidence: float = 0.0
    count: int = 1
    updated_at: str = field(default_factory=_utc_now)
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "TranslationMemoryEntry":
        return cls(
            source_text=str(payload.get("source_text", "") or ""),
            translated_text=str(payload.get("translated_text", "") or ""),
            source_lang=str(payload.get("source_lang", "auto") or "auto"),
            target_lang=str(payload.get("target_lang", "auto") or "auto"),
            dialect=str(payload.get("dialect", "unknown") or "unknown"),
            style=str(payload.get("style", "neutral") or "neutral"),
            domain=str(payload.get("domain", "general") or "general"),
            confidence=float(payload.get("confidence", 0.0) or 0.0),
            count=int(payload.get("count", 1) or 1),
            updated_at=str(payload.get("updated_at", _utc_now()) or _utc_now()),
            metadata=dict(payload.get("metadata", {})) if isinstance(payload.get("metadata", {}), dict) else {},
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_text": self.source_text,
            "translated_text": self.translated_text,
            "source_lang": self.source_lang,
            "target_lang": self.target_lang,
            "dialect": self.dialect,
            "style": self.style,
            "domain": self.domain,
            "confidence": self.confidence,
            "count": self.count,
            "updated_at": self.updated_at,
            "metadata": dict(self.metadata),
            "source_signature": semantic_signature(self.source_text),
        }


class TranslationMemoryStore:
    """A small persistent fuzzy-memory store for translation pairs."""

    def __init__(self, path: Path | None = None, max_entries: int = 4096):
        self._path = path or MEMORY_FILE
        self._max_entries = max(1, int(max_entries))
        self._lock = threading.RLock()
        self._entries: OrderedDict[str, TranslationMemoryEntry] = OrderedDict()
        self._persistence_enabled = True
        self._load()

    def _entry_key(self, source_text: str, source_lang: str, target_lang: str) -> str:
        return "|".join(
            [
                _normalize_lang(source_lang) or "auto",
                _normalize_lang(target_lang) or "auto",
                semantic_signature(source_text),
            ]
        )

    def _load(self) -> None:
        if not self._path.exists():
            return

        try:
            with self._path.open("r", encoding="utf-8") as handle:
                payload = json.load(handle)
        except (OSError, json.JSONDecodeError) as exc:
            logger.debug("Skipping translation memory load: %s", exc)
            return

        entries = payload.get("entries", []) if isinstance(payload, dict) else []
        if not isinstance(entries, list):
            return

        for item in entries:
            if isinstance(item, dict):
                entry = TranslationMemoryEntry.from_dict(item)
                self._entries[self._entry_key(entry.source_text, entry.source_lang, entry.target_lang)] = entry

    def _save_locked(self) -> None:
        if not self._persistence_enabled:
            return

        payload = {
            "entries": [entry.to_dict() for entry in self._entries.values()],
            "updated_at": _utc_now(),
        }

        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            tmp_path = self._path.with_suffix(".tmp")
            with tmp_path.open("w", encoding="utf-8") as handle:
                json.dump(payload, handle, indent=2, ensure_ascii=False)
            tmp_path.replace(self._path)
        except OSError as exc:
            self._persistence_enabled = False
            logger.debug("Translation memory persistence disabled: %s", exc)

    def remember(
        self,
        source_text: str,
        translated_text: str,
        *,
        source_lang: str,
        target_lang: str,
        dialect: str = "unknown",
        style: str = "neutral",
        domain: str = "general",
        confidence: float = 0.0,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        normalized_source = normalize_text(source_text)
        normalized_translation = normalize_text(translated_text)
        if not normalized_source or not normalized_translation:
            return {}

        key = self._entry_key(normalized_source, source_lang, target_lang)
        now = _utc_now()

        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                entry = TranslationMemoryEntry(
                    source_text=normalized_source,
                    translated_text=normalized_translation,
                    source_lang=_normalize_lang(source_lang) or "auto",
                    target_lang=_normalize_lang(target_lang) or "auto",
                    dialect=dialect or "unknown",
                    style=style or "neutral",
                    domain=domain or "general",
                    confidence=float(confidence or 0.0),
                    count=1,
                    updated_at=now,
                    metadata=dict(metadata or {}),
                )
                self._entries[key] = entry
            else:
                if normalized_translation != entry.translated_text:
                    entry.translated_text = normalized_translation
                entry.count += 1
                entry.confidence = max(entry.confidence, float(confidence or 0.0))
                entry.dialect = dialect or entry.dialect
                entry.style = style or entry.style
                entry.domain = domain or entry.domain
                if metadata:
                    entry.metadata = {**entry.metadata, **metadata}
                entry.updated_at = now
                self._entries.move_to_end(key)

            while len(self._entries) > self._max_entries:
                self._entries.popitem(last=False)

            self._save_locked()
            return entry.to_dict()

    def lookup_similar(
        self,
        text: str,
        *,
        source_lang: str | None = None,
        target_lang: str | None = None,
        dialect: str | None = None,
        style: str | None = None,
        domain: str | None = None,
        threshold: float = 0.82,
        limit: int = 5,
    ) -> list[dict[str, Any]]:
        normalized_query = normalize_text(text)
        if not normalized_query:
            return []

        query_signature = semantic_signature(normalized_query)
        query_tokens = _token_set(normalized_query)
        source_filter = _normalize_lang(source_lang)
        target_filter = _normalize_lang(target_lang)
        dialect_filter = _normalize_lang(dialect)
        style_filter = _normalize_lang(style)
        domain_filter = _normalize_lang(domain)

        matches: list[dict[str, Any]] = []
        with self._lock:
            for entry in self._entries.values():
                if source_filter and _normalize_lang(entry.source_lang) != source_filter:
                    continue
                if target_filter and _normalize_lang(entry.target_lang) != target_filter:
                    continue
                if dialect_filter and _normalize_lang(entry.dialect) != dialect_filter:
                    continue
                if style_filter and _normalize_lang(entry.style) != style_filter:
                    continue
                if domain_filter and _normalize_lang(entry.domain) != domain_filter:
                    continue

                entry_signature = semantic_signature(entry.source_text)
                seq_ratio = SequenceMatcher(None, query_signature, entry_signature).ratio()
                entry_tokens = _token_set(entry.source_text)
                union = query_tokens | entry_tokens
                jaccard = len(query_tokens & entry_tokens) / len(union) if union else 0.0
                score = round((seq_ratio * 0.75) + (jaccard * 0.25), 3)

                if score < threshold:
                    continue

                matches.append(
                    {
                        "score": score,
                        "entry": entry.to_dict(),
                    }
                )

        matches.sort(key=lambda item: item["score"], reverse=True)
        return matches[: max(1, int(limit))]

    def best_match(self, text: str, **kwargs: Any) -> dict[str, Any] | None:
        matches = self.lookup_similar(text, **kwargs)
        if not matches:
            return None
        return matches[0]

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()
            self._save_locked()

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "path": str(self._path),
                "count": len(self._entries),
                "entries": [entry.to_dict() for entry in self._entries.values()],
            }


translation_memory_store = TranslationMemoryStore()


__all__ = ["TranslationMemoryEntry", "TranslationMemoryStore", "translation_memory_store"]
