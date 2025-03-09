"""Fast language intent detection for bidirectional translation flows."""

from __future__ import annotations

import logging
import re
from functools import lru_cache
from typing import Any

from langdetect import LangDetectException, detect_langs

from config import config

logger = logging.getLogger(__name__)

_SCRIPT_PATTERNS: dict[str, re.Pattern[str]] = {
    "latin": re.compile(r"[A-Za-z]"),
    "cyrillic": re.compile(r"[\u0400-\u04FF]"),
    "arabic": re.compile(r"[\u0600-\u06FF]"),
    "hebrew": re.compile(r"[\u0590-\u05FF]"),
    "devanagari": re.compile(r"[\u0900-\u097F]"),
    "cjk": re.compile(r"[\u4E00-\u9FFF\u3040-\u30FF\uAC00-\uD7AF]"),
    "greek": re.compile(r"[\u0370-\u03FF]"),
    "thai": re.compile(r"[\u0E00-\u0E7F]"),
}

_LANGUAGE_TO_SCRIPT = {
    "ar": "arabic",
    "fa": "arabic",
    "ur": "arabic",
    "he": "hebrew",
    "iw": "hebrew",
    "ru": "cyrillic",
    "uk": "cyrillic",
    "bg": "cyrillic",
    "sr": "cyrillic",
    "el": "greek",
    "hi": "devanagari",
    "mr": "devanagari",
    "ne": "devanagari",
    "bn": "devanagari",
    "ta": "devanagari",
    "te": "devanagari",
    "ja": "cjk",
    "zh": "cjk",
    "ko": "cjk",
    "th": "thai",
}


def _normalize_lang(value: str | None) -> str:
    if not value:
        return ""
    return value.strip().lower().replace("_", "-")


def _script_for_language(value: str | None) -> str:
    lang = _normalize_lang(value)
    if not lang:
        return ""
    base = lang.split("-")[0]
    return _LANGUAGE_TO_SCRIPT.get(base, "latin")


def _profile_scripts(text: str) -> dict[str, int]:
    profile: dict[str, int] = {}
    for script, pattern in _SCRIPT_PATTERNS.items():
        count = len(pattern.findall(text))
        if count:
            profile[script] = count
    return profile


def _clean_text(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip())


def _extract_detected_lang(text: str) -> tuple[str, float]:
    try:
        candidates = detect_langs(text)
    except LangDetectException:
        return "unknown", 0.0
    except Exception as exc:  # pragma: no cover - defensive
        logger.debug("Language detection failed: %s", exc)
        return "unknown", 0.0

    if not candidates:
        return "unknown", 0.0

    best = candidates[0]
    return best.lang.lower(), float(best.prob)


def _mixed_language(profile: dict[str, int]) -> bool:
    if len(profile) < 2:
        return False

    total = sum(profile.values())
    if total <= 0:
      return False

    dominant = max(profile.values())
    return dominant / total < 0.78


@lru_cache(maxsize=4096)
def _detect_language_intent_cached(
    normalized_text: str,
    normalized_user_lang: str,
    direction: str,
) -> tuple[str, float, bool, bool, str, tuple[str, ...]]:
    if not normalized_text:
        return "unknown", 0.0, False, False, "empty", ()

    if len(normalized_text) < 2:
        return "unknown", 0.0, False, False, "too_short", ()

    detected_lang, confidence = _extract_detected_lang(normalized_text)
    profile = _profile_scripts(normalized_text)
    mixed = _mixed_language(profile)

    if len(normalized_text) < 12:
        confidence = max(0.0, confidence - 0.15)
    if mixed:
        confidence = max(0.0, confidence - 0.08)

    user_lang = _normalize_lang(normalized_user_lang or config.get("target_language", "en"))
    source_lang = detected_lang if detected_lang != "unknown" else "auto"

    needs_translation = True
    reason = "language_mismatch"
    if user_lang and source_lang == user_lang:
        needs_translation = mixed and confidence < 0.92
        reason = "mixed_language" if needs_translation else "already_target_language"
    elif source_lang == "auto":
        needs_translation = True
        reason = "undetected"

    if direction == "outgoing" and user_lang and source_lang == user_lang and not mixed:
        needs_translation = False
        reason = "already_chat_language"

    signals = tuple(f"{script}:{count}" for script, count in sorted(profile.items()))
    return source_lang, round(min(confidence, 0.999), 3), bool(needs_translation), bool(mixed), reason, signals


def detect_language_intent(text: str, user_lang: str, direction: str = "incoming") -> dict[str, Any]:
    """Return a compact translation intent record in milliseconds."""

    normalized_text = _clean_text(text)
    normalized_user_lang = _normalize_lang(user_lang or config.get("target_language", "en"))
    normalized_direction = direction if direction in {"incoming", "outgoing"} else "incoming"

    detected_lang, confidence, needs_translation, mixed_language, reason, signals = _detect_language_intent_cached(
        normalized_text,
        normalized_user_lang,
        normalized_direction,
    )

    return {
        "detected_lang": detected_lang,
        "confidence": confidence,
        "needs_translation": needs_translation,
        "direction": normalized_direction,
        "user_lang": normalized_user_lang or "auto",
        "mixed_language": mixed_language,
        "reason": reason,
        "signals": list(signals),
        "text_length": len(normalized_text),
    }


class LanguageDetectionEngine:
    """Object-oriented facade for callers that prefer a stateful API."""

    def detect(self, text: str, user_lang: str, direction: str = "incoming") -> dict[str, Any]:
        return detect_language_intent(text, user_lang=user_lang, direction=direction)


language_detection_engine = LanguageDetectionEngine()

