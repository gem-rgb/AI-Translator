"""Shared translation routing, memory, and metrics helpers."""

from __future__ import annotations

import copy
import hashlib
import logging
import re
import statistics
import threading
import time
from collections import OrderedDict, defaultdict, deque
from dataclasses import dataclass, field
from typing import Any

from config import config


logger = logging.getLogger(__name__)

_SPACE_RE = re.compile(r"\s+")
_PUNCT_RE = re.compile(r"[^\w\s]", re.UNICODE)
_WORD_RE = re.compile(r"\w+", re.UNICODE)

_PROVIDER_ALIASES = {
    "local": "offline",
    "local_model": "offline",
    "offline_model": "offline",
    "api": "openai",
    "openai_api": "openai",
    "gpt": "openai",
}


def module_available(module_name: str) -> bool:
    """Return True when a module can be imported without raising."""
    try:
        from importlib.util import find_spec

        return find_spec(module_name) is not None
    except Exception:
        return False


def normalize_text(text: str | None) -> str:
    return _SPACE_RE.sub(" ", (text or "")).strip()


def semantic_signature(text: str | None) -> str:
    compact = normalize_text(text).lower()
    compact = _PUNCT_RE.sub("", compact)
    return compact


def normalize_provider_name(name: str | None) -> str:
    provider = normalize_text(name).lower()
    if not provider:
        return ""
    return _PROVIDER_ALIASES.get(provider, provider)


def _hash_parts(*parts: object) -> str:
    digest = hashlib.sha1()
    for part in parts:
        digest.update(str(part).encode("utf-8"))
        digest.update(b"\0")
    return digest.hexdigest()


def _percentile(values: list[float], fraction: float) -> float:
    if not values:
        return 0.0

    ordered = sorted(values)
    index = int(round((len(ordered) - 1) * fraction))
    index = max(0, min(index, len(ordered) - 1))
    return float(ordered[index])


@dataclass(slots=True)
class TranslationRoute:
    provider: str
    reason: str
    fallback_chain: list[str] = field(default_factory=list)
    candidate_pool: list[str] = field(default_factory=list)
    quality_gate: bool = False


@dataclass(slots=True)
class TranslationMemoryEntry:
    original: str
    translated: str
    source_lang: str
    target_lang: str
    style: str
    domain: str
    provider: str
    timestamp: str
    reference_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "original": self.original,
            "translated": self.translated,
            "source_lang": self.source_lang,
            "target_lang": self.target_lang,
            "style": self.style,
            "domain": self.domain,
            "provider": self.provider,
            "timestamp": self.timestamp,
            "reference_id": self.reference_id,
        }


class ConversationMemory:
    """Store recent translations per conversation so context is reusable."""

    def __init__(self, max_messages: int = 12):
        self._max_messages = max(1, int(max_messages))
        self._messages: dict[str, deque[TranslationMemoryEntry]] = {}
        self._seen_references: dict[str, OrderedDict[str, None]] = {}
        self._lock = threading.Lock()

    @property
    def max_messages(self) -> int:
        return self._max_messages

    def set_limit(self, max_messages: int) -> None:
        new_limit = max(1, int(max_messages))
        with self._lock:
            self._max_messages = new_limit
            for conversation_id, entries in list(self._messages.items()):
                trimmed = list(entries)[-new_limit:]
                self._messages[conversation_id] = deque(trimmed, maxlen=new_limit)

    def clear(self, conversation_id: str | None = None) -> None:
        with self._lock:
            if conversation_id is None:
                self._messages.clear()
                self._seen_references.clear()
                return

            self._messages.pop(str(conversation_id), None)
            self._seen_references.pop(str(conversation_id), None)

    def remember(
        self,
        conversation_id: str | None,
        *,
        original: str,
        translated: str,
        source_lang: str,
        target_lang: str,
        style: str,
        domain: str,
        provider: str,
        reference_id: str | int | None = None,
    ) -> bool:
        if not conversation_id:
            return False

        conversation_key = str(conversation_id)
        reference_key = str(reference_id) if reference_id is not None else None
        timestamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

        with self._lock:
            if reference_key is not None:
                seen = self._seen_references.setdefault(conversation_key, OrderedDict())
                if reference_key in seen:
                    return False
                seen[reference_key] = None
                while len(seen) > self._max_messages * 4:
                    seen.popitem(last=False)

            queue = self._messages.setdefault(
                conversation_key,
                deque(maxlen=self._max_messages),
            )
            queue.append(
                TranslationMemoryEntry(
                    original=normalize_text(original),
                    translated=normalize_text(translated),
                    source_lang=source_lang,
                    target_lang=target_lang,
                    style=style,
                    domain=domain,
                    provider=provider,
                    timestamp=timestamp,
                    reference_id=reference_key,
                )
            )
            return True

    def entries(self, conversation_id: str | None, limit: int | None = None) -> list[dict[str, Any]]:
        if not conversation_id:
            return []

        conversation_key = str(conversation_id)
        with self._lock:
            entries = list(self._messages.get(conversation_key, ()))

        if limit is not None:
            entries = entries[-max(0, int(limit)) :]

        return [entry.to_dict() for entry in entries]

    def context_text(self, conversation_id: str | None, limit: int | None = None) -> str:
        entries = self.entries(conversation_id, limit=limit)
        if not entries:
            return ""

        lines: list[str] = []
        for entry in entries:
            style = entry.get("style") or "neutral"
            domain = entry.get("domain") or "general"
            provider = entry.get("provider") or "unknown"
            prefix = f"[{style}/{domain}/{provider}]"
            original = entry.get("original") or ""
            translated = entry.get("translated") or ""
            lines.append(f"{prefix} {original} => {translated}".strip())
        return "\n".join(lines)

    def signature(self, conversation_id: str | None, limit: int | None = None) -> str:
        entries = self.entries(conversation_id, limit=limit)
        if not entries:
            return ""
        return _hash_parts(*(entry.get("original", "") + "|" + entry.get("translated", "") for entry in entries))

    def snapshot(self, conversation_id: str | None = None) -> dict[str, Any]:
        if conversation_id is None:
            with self._lock:
                return {
                    "limit": self._max_messages,
                    "conversations": {
                        key: [entry.to_dict() for entry in value]
                        for key, value in self._messages.items()
                    },
                }

        entries = self.entries(conversation_id)
        return {
            "conversation_id": str(conversation_id),
            "limit": self._max_messages,
            "count": len(entries),
            "entries": entries,
        }


class TranslationMetrics:
    """In-memory metrics for translation routing and provider health."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._started_at = time.monotonic()
        self._totals = defaultdict(int)
        self._provider_stats: dict[str, dict[str, Any]] = {}
        self._language_counts = defaultdict(int)
        self._route_counts = defaultdict(int)
        self._style_counts = defaultdict(int)
        self._domain_counts = defaultdict(int)
        self._recent_events: deque[dict[str, Any]] = deque(maxlen=100)

    def record(
        self,
        provider: str,
        *,
        success: bool,
        cache_hit: bool,
        latency_ms: float,
        route: str = "",
        style: str = "neutral",
        domain: str = "general",
        realtime: bool = False,
        target_lang: str | None = None,
        character_count: int = 0,
        billable_character_count: int | None = None,
    ) -> None:
        provider_name = normalize_provider_name(provider) or "unknown"
        latency_value = float(latency_ms or 0.0)
        target_key = normalize_text(target_lang or "").lower() or "unknown"
        route_key = normalize_text(route).lower() or "unrouted"
        style_key = normalize_text(style).lower() or "neutral"
        domain_key = normalize_text(domain).lower() or "general"
        character_value = max(0, int(character_count or 0))
        if billable_character_count is None:
            billable_value = character_value
        else:
            billable_value = max(0, int(billable_character_count or 0))

        with self._lock:
            self._totals["requests"] += 1
            self._totals["cache_hits"] += int(cache_hit)
            self._totals["successes"] += int(success)
            self._totals["failures"] += int(not success)
            self._totals["realtime_requests"] += int(realtime)
            self._totals["characters"] += character_value
            self._totals["billable_characters"] += billable_value
            self._language_counts[target_key] += 1
            self._route_counts[route_key] += 1
            self._style_counts[style_key] += 1
            self._domain_counts[domain_key] += 1

            stats = self._provider_stats.setdefault(
                provider_name,
                {
                    "requests": 0,
                    "successes": 0,
                    "failures": 0,
                    "cache_hits": 0,
                    "characters": 0,
                    "billable_characters": 0,
                    "latencies": [],
                },
            )
            stats["requests"] += 1
            stats["successes"] += int(success)
            stats["failures"] += int(not success)
            stats["cache_hits"] += int(cache_hit)
            stats["characters"] += character_value
            stats["billable_characters"] += billable_value
            stats["latencies"].append(latency_value)

            self._recent_events.append(
                {
                    "provider": provider_name,
                    "success": success,
                    "cache_hit": cache_hit,
                    "latency_ms": round(latency_value, 3),
                    "route": route,
                    "style": style,
                    "domain": domain,
                    "realtime": realtime,
                    "target_lang": target_lang,
                    "target_key": target_key,
                    "character_count": character_value,
                    "billable_character_count": billable_value,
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
                    "cache_hits": stats["cache_hits"],
                    "characters": stats["characters"],
                    "billable_characters": stats["billable_characters"],
                    "avg_latency_ms": round(statistics.mean(latencies), 3) if latencies else 0.0,
                    "p95_latency_ms": round(_percentile(latencies, 0.95), 3) if latencies else 0.0,
                }

            return {
                "uptime_seconds": round(time.monotonic() - self._started_at, 3),
                "totals": dict(self._totals),
                "providers": providers,
                "languages": dict(self._language_counts),
                "routes": dict(self._route_counts),
                "styles": dict(self._style_counts),
                "domains": dict(self._domain_counts),
                "recent_events": list(self._recent_events),
            }


@dataclass(slots=True)
class TranslationCandidate:
    provider: str
    translated: str
    score: float
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "translated": self.translated,
            "score": round(self.score, 3),
            "metadata": self.metadata,
        }


def score_translation_candidate(
    original: str,
    translated: str,
    *,
    style: str = "neutral",
    domain: str = "general",
) -> float:
    original_clean = normalize_text(original)
    translated_clean = normalize_text(translated)

    if not translated_clean:
        return float("-inf")

    if translated_clean == original_clean:
        score = -5.0
    else:
        score = 2.5

    original_words = len(_WORD_RE.findall(original_clean)) or 1
    translated_words = len(_WORD_RE.findall(translated_clean)) or 1
    ratio = translated_words / original_words
    score -= min(abs(ratio - 1.0), 2.0)

    if translated_clean[:1].isupper():
        score += 0.15

    if translated_clean.endswith((".", "!", "?")):
        score += 0.2

    lower = translated_clean.lower()
    if style in {"formal", "academic"}:
        score += 0.3
        if re.search(r"\b(?:lol|bro|dude|yo)\b", lower):
            score -= 0.7
    elif style in {"casual", "conversational"}:
        score += 0.1

    if domain in {"legal", "medical", "academic"}:
        score += 0.2

    if len(translated_clean) < 2:
        score -= 2.0

    return score


def choose_best_candidate(
    original: str,
    candidates: list[TranslationCandidate],
    *,
    style: str = "neutral",
    domain: str = "general",
) -> TranslationCandidate:
    ranked = sorted(
        candidates,
        key=lambda candidate: (
            score_translation_candidate(original, candidate.translated, style=style, domain=domain),
            candidate.score,
        ),
        reverse=True,
    )
    if not ranked:
        raise ValueError("At least one candidate is required.")
    return ranked[0]


class SmartRouter:
    """Heuristic routing for translation backends."""

    _PRIORITY = ["google", "deepl", "openai", "offline", "mymemory", "pons", "linguee"]

    def __init__(self, settings: Any | None = None):
        self._settings = settings or config

    def select_translation_route(
        self,
        *,
        text: str,
        source_lang: str,
        target_lang: str,
        style: str,
        domain: str,
        realtime: bool,
        provider_hint: str | None,
        available_providers: list[str],
        quality_gate: bool,
    ) -> TranslationRoute:
        available = [normalize_provider_name(name) for name in available_providers]
        available = [name for name in available if name]
        available_set = set(available)
        text_length = len(normalize_text(text))
        configured_provider = normalize_provider_name(self._settings.get("translation_provider", "google"))
        router_mode = normalize_provider_name(self._settings.get("translation_router", "smart")) or "smart"
        configured_mode = normalize_provider_name(self._settings.get("translation_mode", "online")) or "online"
        style_name = normalize_text(style).lower() or "neutral"
        domain_name = normalize_text(domain).lower() or "general"
        explicit = normalize_provider_name(provider_hint)

        candidate_pool: list[str] = []

        def append_candidate(name: str | None) -> None:
            provider = normalize_provider_name(name)
            if provider and provider in available_set and provider not in candidate_pool:
                candidate_pool.append(provider)

        if explicit and explicit not in {"smart", "auto"}:
            append_candidate(explicit)
            for fallback in self._PRIORITY:
                append_candidate(fallback)
            if candidate_pool:
                reason = "explicit provider request"
                return TranslationRoute(
                    provider=candidate_pool[0],
                    reason=reason,
                    fallback_chain=candidate_pool[1:],
                    candidate_pool=candidate_pool,
                    quality_gate=quality_gate,
                )

        if router_mode == "manual" and configured_provider:
            append_candidate(configured_provider)
            for fallback in self._PRIORITY:
                append_candidate(fallback)
            if candidate_pool:
                return TranslationRoute(
                    provider=candidate_pool[0],
                    reason="manual router mode",
                    fallback_chain=candidate_pool[1:],
                    candidate_pool=candidate_pool,
                    quality_gate=quality_gate,
                )

        if configured_mode == "offline" and "offline" in available_set:
            append_candidate("offline")
            for fallback in self._PRIORITY:
                append_candidate(fallback)
            return TranslationRoute(
                provider=candidate_pool[0],
                reason="offline translation mode",
                fallback_chain=candidate_pool[1:],
                candidate_pool=candidate_pool,
                quality_gate=quality_gate,
            )

        if realtime and "offline" in available_set:
            append_candidate("offline")
            for fallback in self._PRIORITY:
                append_candidate(fallback)
            return TranslationRoute(
                provider=candidate_pool[0],
                reason="realtime prefers local provider",
                fallback_chain=candidate_pool[1:],
                candidate_pool=candidate_pool,
                quality_gate=quality_gate,
            )

        if domain_name in {"legal", "medical"}:
            append_candidate("deepl")
            append_candidate("openai")
            append_candidate(configured_provider)
            for fallback in self._PRIORITY:
                append_candidate(fallback)
            if candidate_pool:
                return TranslationRoute(
                    provider=candidate_pool[0],
                    reason=f"domain routing for {domain_name}",
                    fallback_chain=candidate_pool[1:],
                    candidate_pool=candidate_pool,
                    quality_gate=quality_gate,
                )

        if style_name in {"formal", "academic"}:
            append_candidate("openai")
            append_candidate("deepl")
            append_candidate(configured_provider)
            for fallback in self._PRIORITY:
                append_candidate(fallback)
            if candidate_pool:
                return TranslationRoute(
                    provider=candidate_pool[0],
                    reason=f"style routing for {style_name}",
                    fallback_chain=candidate_pool[1:],
                    candidate_pool=candidate_pool,
                    quality_gate=quality_gate,
                )

        if text_length < 100:
            append_candidate("google")
            append_candidate(configured_provider)
            for fallback in self._PRIORITY:
                append_candidate(fallback)
            if candidate_pool:
                return TranslationRoute(
                    provider=candidate_pool[0],
                    reason="short text prefers fast provider",
                    fallback_chain=candidate_pool[1:],
                    candidate_pool=candidate_pool,
                    quality_gate=quality_gate,
                )

        if configured_provider:
            append_candidate(configured_provider)

        for fallback in self._PRIORITY:
            append_candidate(fallback)

        if not candidate_pool:
            candidate_pool = available or ["google"]

        reason = "configured provider"
        if router_mode == "smart":
            reason = "smart default routing"
        elif explicit:
            reason = "explicit provider request"

        return TranslationRoute(
            provider=candidate_pool[0],
            reason=reason,
            fallback_chain=candidate_pool[1:],
            candidate_pool=candidate_pool,
            quality_gate=quality_gate,
        )


def translation_cache_key(
    *,
    text: str,
    source_lang: str,
    target_lang: str,
    style: str,
    domain: str,
    provider: str,
    conversation_id: str | None,
    realtime: bool,
    memory_signature_value: str,
    quality_gate: bool,
) -> tuple[Any, ...]:
    return (
        semantic_signature(text),
        source_lang,
        target_lang,
        style,
        domain,
        normalize_provider_name(provider),
        str(conversation_id or ""),
        bool(realtime),
        memory_signature_value,
        bool(quality_gate),
    )
