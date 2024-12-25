"""Intent and emotion detection heuristics for translation tone control."""

from __future__ import annotations

import re
from typing import Any

from translation_runtime import normalize_text

_WORD_RE = re.compile(r"[\w']+", re.UNICODE)

QUESTION_WORDS = {
    "what",
    "when",
    "where",
    "why",
    "how",
    "who",
    "which",
    "je",
    "je?",
    "nani",
    "lini",
    "vipi",
    "mbona",
    "gani",
}

COMMAND_WORDS = {
    "please",
    "tafadhali",
    "kindly",
    "let",
    "enda",
    "leta",
    "fanya",
    "ongeza",
    "send",
    "reply",
    "angalia",
    "sikiliza",
}

POLITE_MARKERS = {
    "tafadhali",
    "kindly",
    "please",
    "naomba",
    "samahani",
    "asante",
}

URGENT_MARKERS = {
    "haraka",
    "mara",
    "sasa",
    "urgent",
    "emergency",
    "help",
    "msaada",
    "nisaidie",
    "tafadhali haraka",
}

ANGRY_MARKERS = {
    "nimekasirika",
    "mbaya",
    "mshenzi",
    "mpumbavu",
    "idiot",
    "stupid",
    "hata",
    "siwezi",
}


def detect_intent(text: str) -> dict[str, Any]:
    normalized = normalize_text(text).lower()
    if not normalized:
        return {"type": "statement", "emotion": "neutral"}

    token_list = _WORD_RE.findall(normalized)
    tokens = set(token_list)
    first_token = token_list[0] if token_list else ""
    is_question = "?" in normalized or bool(tokens & QUESTION_WORDS) or normalized.startswith(("who ", "what ", "when ", "where ", "why ", "how ", "je ", "nani ", "lini ", "vipi "))
    is_command = bool(tokens & COMMAND_WORDS) or normalized.startswith(("please ", "tafadhali ", "enda ", "leta ", "fanya ", "angalia ", "sikiliza "))

    if is_question:
        intent_type = "question"
    elif is_command:
        intent_type = "command"
    else:
        intent_type = "statement"

    emotion = "neutral"
    if any(marker in normalized for marker in URGENT_MARKERS) or ("!" in normalized and any(token in tokens for token in {"help", "msaada", "sasa", "haraka"})):
        emotion = "urgent"
    elif any(marker in normalized for marker in ANGRY_MARKERS) or normalized.count("!") >= 2:
        emotion = "angry"
    elif any(marker in normalized for marker in POLITE_MARKERS):
        emotion = "polite"
    elif intent_type == "command" and first_token in {"please", "tafadhali", "kindly", "naomba"}:
        emotion = "polite"

    return {"type": intent_type, "emotion": emotion}


__all__ = ["detect_intent"]
