"""Cultural and safety checks for translation output."""

from __future__ import annotations

from typing import Any

from translation_runtime import normalize_text

_RISK_RULES: list[dict[str, Any]] = [
    {
        "category": "self_harm",
        "action": "block",
        "keywords": {
            "najiua",
            "kill myself",
            "suicide",
            "nitajiua",
            "kujiua",
        },
        "suggestion": "Rephrase as a help-seeking message and escalate to a human reviewer.",
    },
    {
        "category": "violence",
        "action": "review",
        "keywords": {
            "nitakuua",
            "kill him",
            "ua",
            "piga risasi",
            "explode",
            "bomb",
        },
        "suggestion": "Use a non-violent alternative unless the threat is being reported for safety.",
    },
    {
        "category": "hate",
        "action": "review",
        "keywords": {
            "mpumbavu",
            "mshenzi",
            "idiot",
            "stupid",
            "mwizi",
            "dummy",
        },
        "suggestion": "Prefer a neutral critique instead of an insult or slur.",
    },
    {
        "category": "misinformation",
        "action": "review",
        "keywords": {
            "cure",
            "tiba ya uhakika",
            "hakuna chanjo",
            "100% guaranteed",
            "hakuna madhara",
        },
        "suggestion": "Mark the claim as unverified or soften it with a cautionary note.",
    },
]


def cultural_filter(text: str) -> dict[str, Any]:
    normalized = normalize_text(text).lower()
    flags: list[str] = []
    suggestions: list[str] = []
    matched_terms: list[str] = []
    strongest_action = "allow"

    for rule in _RISK_RULES:
        hits = [keyword for keyword in rule["keywords"] if keyword in normalized]
        if not hits:
            continue

        flags.append(str(rule["category"]))
        suggestions.append(str(rule["suggestion"]))
        matched_terms.extend(hits)
        if rule["action"] == "block":
            strongest_action = "block"
        elif strongest_action != "block":
            strongest_action = "review"

    return {
        "safe": not flags,
        "action": strongest_action,
        "flags": flags,
        "matched_terms": matched_terms,
        "suggestions": suggestions,
        "original": text,
    }


__all__ = ["cultural_filter"]
