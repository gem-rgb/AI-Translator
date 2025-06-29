"""Consensus translation across multiple providers."""

from __future__ import annotations

import logging
import socket
import statistics
from functools import lru_cache
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Any

from config import config
from dialect_engine import detect_kimeru_dialect
from intent_detector import detect_intent
from safety_filter import cultural_filter
from translation_memory import translation_memory_store
from translation_runtime import normalize_text, score_translation_candidate, semantic_signature
from translator import translator


logger = logging.getLogger(__name__)


@dataclass(slots=True)
class EngineCandidate:
    provider: str
    translation: str
    source_lang: str
    target_lang: str
    route: str = ""
    raw: dict[str, Any] = field(default_factory=dict)
    semantic_score: float = 0.0
    fluency_score: float = 0.0
    length_score: float = 0.0
    final_score: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "translation": self.translation,
            "source_lang": self.source_lang,
            "target_lang": self.target_lang,
            "route": self.route,
            "semantic_score": round(self.semantic_score, 3),
            "fluency_score": round(self.fluency_score, 3),
            "length_score": round(self.length_score, 3),
            "final_score": round(self.final_score, 3),
            "raw": self.raw,
        }


def _normalize_lang(value: str | None) -> str:
    return (value or "").strip().lower().replace("_", "-")


def _normalize_provider(value: str | None) -> str:
    return _normalize_lang(value).replace("-", "")


@lru_cache(maxsize=1)
def _has_network() -> bool:
    try:
        with socket.create_connection(("1.1.1.1", 53), timeout=0.25):
            return True
    except OSError:
        return False


def _provider_sequence(context: dict[str, Any]) -> list[str]:
    requested = [
        _normalize_provider(item)
        for item in context.get("preferred_providers", [])
        if _normalize_provider(item)
    ]
    explicit = _normalize_provider(context.get("provider"))
    if explicit:
        requested = [explicit, *requested]
    if requested:
        unique: list[str] = []
        for provider in requested:
            if provider and provider not in unique:
                unique.append(provider)
        return unique

    if context.get("offline") or str(config.get("translation_mode", "online")).lower() == "offline":
        return ["offline"]

    if not _has_network():
        return ["offline"]

    return ["google", "mymemory", "openai"]


def _call_provider(provider: str, text: str, source: str, target: str, context: dict[str, Any]) -> dict[str, Any]:
    result = translator.process_text(
        text,
        source_lang=source,
        target_lang=target,
        provider=provider,
        style=context.get("style") or config.get("translation_style", "neutral"),
        domain=context.get("domain") or config.get("translation_domain", "general"),
        conversation_id=context.get("conversation_id") or context.get("chat_id"),
        realtime=bool(context.get("realtime", False)),
        use_memory=bool(context.get("use_memory", True)),
        quality_gate=bool(context.get("quality_gate", False)),
        reference_id=context.get("reference_id"),
        metadata=context.get("metadata") or {},
    )
    if isinstance(result, dict):
        payload = dict(result)
    else:
        payload = {"translated": str(result), "provider": provider}

    payload.setdefault("provider", provider)
    payload.setdefault("translated", payload.get("translation", text))
    payload.setdefault("translation", payload.get("translated", text))
    return payload


def translate_google(text: str, source: str, target: str, context: dict[str, Any] | None = None) -> dict[str, Any]:
    return _call_provider("google", text, source, target, dict(context or {}))


def translate_mymemory(text: str, source: str, target: str, context: dict[str, Any] | None = None) -> dict[str, Any]:
    return _call_provider("mymemory", text, source, target, dict(context or {}))


def translate_llm(text: str, source: str, target: str, context: dict[str, Any] | None = None) -> dict[str, Any]:
    return _call_provider("openai", text, source, target, dict(context or {}))


def _fluency_score(original: str, translated: str, *, style: str, domain: str) -> float:
    raw = score_translation_candidate(original, translated, style=style, domain=domain)
    normalized = (raw + 5.0) / 10.0
    return max(0.0, min(1.0, normalized))


def _length_score(lengths: list[int], text: str) -> float:
    if not lengths:
        return 0.0
    median_length = statistics.median(lengths)
    if median_length <= 0:
        return 0.0
    diff = abs(len(text) - median_length)
    return max(0.0, 1.0 - min(diff / max(median_length, 1), 1.0))


def select_best_translation(
    results: list[dict[str, Any]],
    *,
    original_text: str,
    style: str = "neutral",
    domain: str = "general",
) -> dict[str, Any]:
    if not results:
        return {
            "translation": normalize_text(original_text),
            "translated": normalize_text(original_text),
            "confidence": 0.0,
            "alternatives": [],
            "provider": "passthrough",
            "candidates": [],
        }

    normalized_texts = [normalize_text(str(item.get("translation") or item.get("translated") or "")) for item in results]
    lengths = [len(text) for text in normalized_texts if text]
    candidates: list[EngineCandidate] = []

    for index, result in enumerate(results):
        translated = normalize_text(str(result.get("translation") or result.get("translated") or ""))
        provider = _normalize_provider(str(result.get("provider") or "google")) or "google"
        source_lang = _normalize_lang(str(result.get("source_lang") or "auto")) or "auto"
        target_lang = _normalize_lang(str(result.get("target_lang") or "auto")) or "auto"
        semantic_scores = [
            SequenceMatcher(
                None,
                semantic_signature(translated),
                semantic_signature(other),
            ).ratio()
            for other_index, other in enumerate(normalized_texts)
            if other_index != index and other
        ]
        semantic_score = sum(semantic_scores) / len(semantic_scores) if semantic_scores else 1.0
        fluency_score = _fluency_score(original_text, translated, style=style, domain=domain)
        length_score = _length_score(lengths, translated)
        final_score = (semantic_score * 0.5) + (fluency_score * 0.3) + (length_score * 0.2)
        candidates.append(
            EngineCandidate(
                provider=provider,
                translation=translated or normalize_text(original_text),
                source_lang=source_lang,
                target_lang=target_lang,
                route=str(result.get("route") or ""),
                raw=dict(result),
                semantic_score=semantic_score,
                fluency_score=fluency_score,
                length_score=length_score,
                final_score=final_score,
            )
        )

    ranked = sorted(candidates, key=lambda item: (item.final_score, item.semantic_score, item.fluency_score), reverse=True)
    best = ranked[0]
    alternatives = [candidate.translation for candidate in ranked[1:] if candidate.translation and candidate.translation != best.translation]

    return {
        "translation": best.translation,
        "translated": best.translation,
        "confidence": round(max(0.0, min(1.0, best.final_score)), 3),
        "alternatives": alternatives,
        "provider": best.provider,
        "candidates": [candidate.to_dict() for candidate in ranked],
    }


def multi_engine_translate(text: str, source: str, target: str, context: dict[str, Any] | None = None) -> dict[str, Any]:
    context = dict(context or {})
    normalized_text = normalize_text(text)
    source_lang = _normalize_lang(source) or "auto"
    target_lang = _normalize_lang(target) or _normalize_lang(config.get("target_language", "en")) or "en"
    style = str(context.get("style") or config.get("translation_style", "neutral") or "neutral")
    domain = str(context.get("domain") or config.get("translation_domain", "general") or "general")
    intent = detect_intent(normalized_text)
    dialect = detect_kimeru_dialect(normalized_text)
    safety = cultural_filter(normalized_text)
    profile = context.get("profile") or context.get("user_profile")

    memory_hit = translation_memory_store.best_match(
        normalized_text,
        source_lang=source_lang,
        target_lang=target_lang,
        style=style,
        domain=domain,
        dialect=dialect if dialect != "unknown" else None,
    )
    if memory_hit and float(memory_hit.get("score", 0.0) or 0.0) >= 0.94:
        entry = dict(memory_hit["entry"])
        translated = normalize_text(str(entry.get("translated_text") or normalized_text))
        result = {
            "translation": translated,
            "translated": translated,
            "confidence": float(memory_hit["score"]),
            "alternatives": [item for item in entry.get("metadata", {}).get("alternatives", []) if item],
            "provider": "memory",
            "source_lang": source_lang,
            "target_lang": target_lang,
            "dialect": dialect,
            "intent": intent,
            "safety": safety,
            "memory_hit": True,
            "offline_mode": bool(context.get("offline") or str(config.get("translation_mode", "online")).lower() == "offline"),
            "candidates": [
                {
                    "provider": "memory",
                    "translation": translated,
                    "final_score": float(memory_hit["score"]),
                    "raw": entry,
                }
            ],
        }
        if hasattr(profile, "observe_usage"):
            try:
                profile.observe_usage(
                    normalized_text,
                    translated_text=translated,
                    tone=intent.get("emotion"),
                    domain=domain,
                    intent=intent,
                    dialect=dialect,
                    confidence=float(memory_hit["score"]),
                    metadata={"provider": "memory"},
                )
            except Exception:  # pragma: no cover - defensive
                logger.debug("Failed to update user profile from memory hit", exc_info=True)
        return result

    provider_results: list[dict[str, Any]] = []
    offline_mode = bool(context.get("offline") or str(config.get("translation_mode", "online")).lower() == "offline")

    for provider_name in _provider_sequence(context):
        try:
            if provider_name == "google":
                provider_results.append(translate_google(normalized_text, source_lang, target_lang, context))
            elif provider_name == "mymemory":
                provider_results.append(translate_mymemory(normalized_text, source_lang, target_lang, context))
            elif provider_name == "openai":
                provider_results.append(translate_llm(normalized_text, source_lang, target_lang, context))
            elif provider_name == "offline":
                provider_results.append(
                    _call_provider("offline", normalized_text, source_lang, target_lang, context)
                )
            else:
                provider_results.append(_call_provider(provider_name, normalized_text, source_lang, target_lang, context))
        except Exception as exc:
            logger.debug("Multi-engine provider %s failed: %s", provider_name, exc)

    consensus = select_best_translation(
        provider_results,
        original_text=normalized_text,
        style=style,
        domain=domain,
    )
    translated = normalize_text(str(consensus.get("translation") or normalized_text))
    confidence = float(consensus.get("confidence", 0.0) or 0.0)

    if translated and translated != normalized_text:
        translation_memory_store.remember(
            normalized_text,
            translated,
            source_lang=source_lang,
            target_lang=target_lang,
            dialect=dialect,
            style=style,
            domain=domain,
            confidence=confidence,
            metadata={
                "intent": intent,
                "safety": safety,
                "provider": consensus.get("provider"),
            },
        )

    if hasattr(profile, "observe_usage"):
        try:
            profile.observe_usage(
                normalized_text,
                translated_text=translated,
                tone=intent.get("emotion"),
                domain=domain,
                intent=intent,
                dialect=dialect,
                confidence=confidence,
                metadata={
                    "provider": consensus.get("provider"),
                    "safety": safety,
                    "offline_mode": offline_mode,
                },
            )
        except Exception:  # pragma: no cover - defensive
            logger.debug("Failed to update user profile", exc_info=True)

    return {
        "translation": translated,
        "translated": translated,
        "confidence": confidence,
        "alternatives": consensus.get("alternatives", []),
        "provider": consensus.get("provider", "google"),
        "source_lang": source_lang,
        "target_lang": target_lang,
        "dialect": dialect,
        "intent": intent,
        "safety": safety,
        "memory_hit": False,
        "offline_mode": offline_mode,
        "candidates": consensus.get("candidates", []),
    }


__all__ = [
    "EngineCandidate",
    "multi_engine_translate",
    "select_best_translation",
    "translate_google",
    "translate_llm",
    "translate_mymemory",
]
