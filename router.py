"""Translation routing and bidirectional orchestration."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from config import config
from context_manager import chat_context_manager
from dialect_engine import detect_kimeru_dialect
from detector import detect_language_intent
from intent_detector import detect_intent
from safety_filter import cultural_filter
from translation_memory import translation_memory_store
from translator import translator

logger = logging.getLogger(__name__)


def _normalize_lang(value: str | None) -> str:
    if not value:
        return ""
    return value.strip().lower().replace("_", "-")


def _normalize_provider(name: str | None) -> str:
    return _normalize_lang(name).replace("-", "")


def _provider_available(name: str, available: set[str]) -> bool:
    normalized = _normalize_provider(name)
    return normalized in {_normalize_provider(item) for item in available}


def _translator_for_context(context: dict[str, Any] | None) -> Any:
    if not context:
        return translator

    candidate = context.get("translator")
    return candidate if candidate is not None else translator


def _available_providers(translator_engine: Any) -> set[str]:
    try:
        catalog = translator_engine.available_providers()
    except Exception as exc:  # pragma: no cover - defensive fallback
        logger.debug("Failed to inspect available providers: %s", exc)
        return set()

    return {
        str(item.get("name", "")).strip().lower()
        for item in catalog
        if item.get("available")
    }


@dataclass(slots=True)
class RouteDecision:
    provider: str
    reason: str
    target_lang: str
    source_lang: str
    direction: str
    needs_translation: bool
    confidence: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "reason": self.reason,
            "target_lang": self.target_lang,
            "source_lang": self.source_lang,
            "direction": self.direction,
            "needs_translation": self.needs_translation,
            "confidence": self.confidence,
        }


class TranslationRouter:
    """Heuristic router that chooses translation providers and bidirectional flow."""

    def __init__(self):
        self._translator = translator

    def select_provider(
        self,
        text: str,
        source_lang: str,
        target_lang: str,
        context: dict[str, Any] | None = None,
        *,
        available_providers: set[str] | None = None,
    ) -> RouteDecision:
        context = dict(context or {})
        available = {
            _normalize_provider(name)
            for name in (available_providers or set())
            if _normalize_provider(name)
        }
        if not available:
            available = _available_providers(_translator_for_context(context))
        provider_hint = _normalize_provider(context.get("provider"))
        domain = _normalize_lang(context.get("domain") or config.get("translation_domain", "general"))
        style = _normalize_lang(context.get("style") or config.get("translation_style", "neutral"))
        realtime = bool(context.get("realtime", False))
        voice = bool(context.get("voice", False))
        length = len(text or "")

        if provider_hint and _provider_available(provider_hint, available):
            provider = provider_hint
            reason = "explicit_hint"
        elif domain == "legal" and _provider_available("deepl", available):
            provider = "deepl"
            reason = "legal_domain"
        elif domain in {"medical", "academic", "business"} and _provider_available("deepl", available):
            provider = "deepl"
            reason = f"{domain}_domain"
        elif style in {"formal", "academic"} and _provider_available("deepl", available):
            provider = "deepl"
            reason = f"{style}_style"
        elif realtime or voice:
            if _provider_available("offline", available):
                provider = "offline"
                reason = "realtime_local_fallback"
            elif _provider_available("google", available):
                provider = "google"
                reason = "realtime_short_text"
            else:
                provider = next(iter(sorted(available)), "google")
                reason = "realtime_available_fallback"
        elif length < 100 and _provider_available("google", available):
            provider = "google"
            reason = "short_text_google"
        elif length > 180 and _provider_available("deepl", available):
            provider = "deepl"
            reason = "long_text_deepl"
        elif _provider_available("offline", available):
            provider = "offline"
            reason = "offline_fallback"
        else:
            provider = next(iter(sorted(available)), "google")
            reason = "default_available"

        return RouteDecision(
            provider=provider,
            reason=reason,
            target_lang=_normalize_lang(target_lang or config.get("target_language", "en")) or "en",
            source_lang=_normalize_lang(source_lang or "auto") or "auto",
            direction=str(context.get("direction", "incoming")),
            needs_translation=bool(context.get("needs_translation", True)),
            confidence=float(context.get("confidence", 0.0) or 0.0),
        )

    def translate(
        self,
        text: str,
        source_lang: str,
        target_lang: str,
        context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        context = dict(context or {})
        direction = context.get("direction", "incoming")
        user_lang = _normalize_lang(context.get("user_lang") or target_lang)
        translator_engine = _translator_for_context(context)
        available = _available_providers(translator_engine)
        comparison_lang = _normalize_lang(target_lang if direction == "outgoing" else user_lang) or _normalize_lang(user_lang) or _normalize_lang(target_lang)
        intent = detect_language_intent(text, user_lang=comparison_lang, direction=direction)
        content_intent = detect_intent(text)
        dialect = detect_kimeru_dialect(text)
        safety = cultural_filter(text)
        chat_id = context.get("chat_id")
        if chat_id is not None and direction != "outgoing":
            chat_context_manager.observe_language(
                chat_id,
                intent["detected_lang"],
                direction=direction,
                confidence=float(intent["confidence"] or 0.0),
            )

        effective_target = _normalize_lang(target_lang or user_lang or config.get("target_language", "en")) or "en"
        effective_source = _normalize_lang(source_lang or intent["detected_lang"] or "auto") or "auto"
        should_translate = bool(intent["needs_translation"])

        chat_mode = context.get("translation_mode") or (
            chat_context_manager.get_context(chat_id).get("translation_mode") if chat_id is not None else "auto"
        )
        if chat_mode == "manual":
            should_translate = False
        elif chat_mode == "always":
            should_translate = True

        if not should_translate or effective_source == effective_target:
            result = {
                "original": text,
                "translated": text,
                "source_lang": effective_source,
                "target_lang": effective_target,
                "provider": "passthrough",
                "route": "pass_through",
                "style": context.get("style") or config.get("translation_style", "neutral"),
                "domain": context.get("domain") or config.get("translation_domain", "general"),
                "conversation_id": chat_id,
                "was_translated": False,
                "filter_reason": "already_target_language" if effective_source == effective_target else "manual_or_pass_through",
                "memory_used": False,
                "from_cache": False,
                "quality_gate": bool(context.get("quality_gate", False)),
                "latency_ms": 0.0,
                "provider_candidates": [],
                "provider_errors": [],
                "metadata": context.get("metadata") or {},
                "detected_lang": intent["detected_lang"],
                "confidence": intent["confidence"],
                "needs_translation": False,
                "direction": direction,
                "intent": content_intent,
                "dialect": dialect,
                "cultural_filter": safety,
                "route_decision": {
                    "provider": "passthrough",
                    "reason": "no_translation_needed",
                },
            }
            logger.info(
                "route=%s direction=%s source=%s target=%s confidence=%.3f text=%s",
                result["route"],
                direction,
                effective_source,
                effective_target,
                intent["confidence"],
                text[:80],
            )
            return result

        memory_match = None
        if bool(context.get("use_translation_memory", True)):
            try:
                memory_match = translation_memory_store.best_match(
                    text,
                    source_lang=effective_source,
                    target_lang=effective_target,
                    dialect=dialect if dialect != "unknown" else None,
                    style=context.get("style") or config.get("translation_style", "neutral"),
                    domain=context.get("domain") or config.get("translation_domain", "general"),
                )
            except Exception as exc:  # pragma: no cover - defensive fallback
                logger.debug("Translation memory lookup failed: %s", exc)

        if memory_match and float(memory_match.get("score", 0.0) or 0.0) >= 0.94:
            entry = dict(memory_match.get("entry") or {})
            translated_value = str(entry.get("translated_text") or text)
            result = {
                "original": text,
                "translated": translated_value,
                "source_lang": effective_source,
                "target_lang": effective_target,
                "provider": "memory",
                "route": "translation_memory",
                "style": context.get("style") or config.get("translation_style", "neutral"),
                "domain": context.get("domain") or config.get("translation_domain", "general"),
                "conversation_id": chat_id,
                "was_translated": translated_value.strip() != text.strip(),
                "filter_reason": None,
                "memory_used": True,
                "from_cache": False,
                "quality_gate": bool(context.get("quality_gate", False)),
                "latency_ms": 0.0,
                "provider_candidates": [entry],
                "provider_errors": [],
                "metadata": context.get("metadata") or {},
                "detected_lang": intent["detected_lang"],
                "confidence": max(float(intent["confidence"] or 0.0), float(memory_match.get("score", 0.0) or 0.0)),
                "needs_translation": True,
                "direction": direction,
                "intent": content_intent,
                "dialect": dialect,
                "cultural_filter": safety,
                "route_decision": {
                    "provider": "memory",
                    "reason": "translation_memory_hit",
                },
            }
            logger.info(
                "route=%s provider=%s direction=%s source=%s target=%s confidence=%.3f text=%s",
                result["route"],
                result.get("provider"),
                direction,
                result.get("source_lang"),
                result.get("target_lang"),
                result.get("confidence", 0.0),
                text[:80],
            )
            return result

        decision = self.select_provider(
            text,
            effective_source,
            effective_target,
            context,
            available_providers=available,
        )
        translation = translator_engine.process_text(
            text,
            target_lang=effective_target,
            source_lang=effective_source,
            style=context.get("style") or config.get("translation_style", "neutral"),
            domain=context.get("domain") or config.get("translation_domain", "general"),
            conversation_id=chat_id,
            provider=decision.provider,
            realtime=bool(context.get("realtime", direction == "incoming")),
            use_memory=bool(context.get("use_memory", True)),
            quality_gate=context.get("quality_gate"),
            reference_id=context.get("reference_id"),
            metadata=context.get("metadata") or {},
        )
        translation["detected_lang"] = intent["detected_lang"]
        translation["confidence"] = intent["confidence"]
        translation["needs_translation"] = True
        translation["direction"] = direction
        translation["intent"] = content_intent
        translation["dialect"] = dialect
        translation["cultural_filter"] = safety
        translation["route_decision"] = decision.to_dict()
        translation["chat_context"] = chat_context_manager.get_context(chat_id) if chat_id is not None else {}
        if translation.get("was_translated") and translation.get("translated") and translation.get("translated") != text:
            try:
                translation_memory_store.remember(
                    text,
                    str(translation.get("translated") or text),
                    source_lang=translation.get("source_lang", effective_source),
                    target_lang=translation.get("target_lang", effective_target),
                    dialect=dialect,
                    style=context.get("style") or config.get("translation_style", "neutral"),
                    domain=context.get("domain") or config.get("translation_domain", "general"),
                    confidence=float(translation.get("confidence", intent["confidence"]) or 0.0),
                    metadata={
                        **(context.get("metadata") or {}),
                        "direction": direction,
                        "intent": content_intent,
                        "cultural_filter": safety,
                    },
                )
            except Exception as exc:  # pragma: no cover - defensive fallback
                logger.debug("Translation memory save failed: %s", exc)
        logger.info(
            "route=%s provider=%s direction=%s source=%s target=%s confidence=%.3f text=%s",
            decision.reason,
            translation.get("provider"),
            direction,
            translation.get("source_lang"),
            translation.get("target_lang"),
            intent["confidence"],
            text[:80],
        )
        return translation

    def route_bidirectional_translation(
        self,
        text: str,
        *,
        user_lang: str,
        chat_id: str | int | None = None,
        direction: str = "incoming",
        source_lang: str = "auto",
        target_lang: str | None = None,
        context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        merged_context = dict(context or {})
        merged_context["chat_id"] = chat_id
        merged_context["user_lang"] = user_lang
        merged_context["direction"] = direction if direction in {"incoming", "outgoing"} else "incoming"

        if chat_id is not None:
            chat_snapshot = chat_context_manager.get_context(chat_id)
            if merged_context["direction"] == "outgoing":
                merged_context.setdefault("translation_mode", chat_snapshot.get("translation_mode", "auto"))
                merged_context.setdefault("target_lang", chat_context_manager.resolve_language(chat_id, fallback=user_lang))
            else:
                merged_context.setdefault("target_lang", user_lang)

        effective_target = _normalize_lang(target_lang or merged_context.get("target_lang") or user_lang) or "en"
        result = self.translate(
            text,
            source_lang=source_lang,
            target_lang=effective_target,
            context=merged_context,
        )
        result["bidirectional"] = True
        result["chat_id"] = str(chat_id) if chat_id is not None else None
        result["user_lang"] = _normalize_lang(user_lang) or "auto"
        return result


translation_router = TranslationRouter()


def route_translation(text, source_lang, target_lang, context):
    """Return the translated text for compatibility with the requested signature."""

    result = translation_router.translate(text, source_lang, target_lang, context)
    return result["translated"]


def route_translation_details(text, source_lang, target_lang, context):
    """Return the structured translation result with routing metadata."""

    return translation_router.translate(text, source_lang, target_lang, context)


def route_bidirectional_translation(
    text: str,
    *,
    user_lang: str,
    chat_id: str | int | None = None,
    direction: str = "incoming",
    source_lang: str = "auto",
    target_lang: str | None = None,
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return a routed translation decision for incoming or outgoing content."""

    return translation_router.route_bidirectional_translation(
        text,
        user_lang=user_lang,
        chat_id=chat_id,
        direction=direction,
        source_lang=source_lang,
        target_lang=target_lang,
        context=context,
    )
