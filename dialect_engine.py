"""Best-effort Kimeru dialect detection heuristics."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)

_TOKEN_RE = re.compile(r"[\w'’\-]+", re.UNICODE)

# Starter lexical markers. These are intentionally conservative and should be
# extended with real Meru corpora when available.
_DIALECT_MARKERS: dict[str, set[str]] = {
    "imenti": {"mũno", "ũrĩa", "tũrĩ", "rĩa", "nĩwe", "mũciĩ", "rĩu"},
    "tigania": {"gũcoka", "kũ", "gũ", "ndũ", "rũ", "thĩ"},
    "igembe": {"nĩgũ", "rĩu", "mũrata", "kĩ", "ng'", "wĩ"},
    "mwimbi": {"tũ", "kĩrĩa", "kũrĩ", "mũrĩ", "gũt", "rĩ"},
}


@dataclass(slots=True)
class DialectMatch:
    dialect: str
    score: int
    matched_terms: list[str]

    def to_dict(self) -> dict[str, Any]:
        return {
            "dialect": self.dialect,
            "score": self.score,
            "matched_terms": list(self.matched_terms),
        }


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip()).lower()


def _score_dialect(text: str, dialect: str, markers: set[str]) -> DialectMatch:
    normalized = _normalize(text)
    tokens = _TOKEN_RE.findall(normalized)
    matched: list[str] = []

    for marker in sorted(markers, key=len, reverse=True):
        if not marker:
            continue
        if any(token == marker or marker in token for token in tokens) or marker in normalized:
            matched.append(marker)

    return DialectMatch(dialect=dialect, score=len(matched), matched_terms=matched)


def _best_match(text: str) -> DialectMatch | None:
    matches = [_score_dialect(text, dialect, markers) for dialect, markers in _DIALECT_MARKERS.items()]
    ranked = sorted(matches, key=lambda item: (item.score, len(item.matched_terms)), reverse=True)
    if not ranked or ranked[0].score <= 0:
        return None
    if len(ranked) > 1 and ranked[0].score == ranked[1].score:
        return None
    if ranked[0].score < 2:
        return None
    return ranked[0]


def detect_kimeru_dialect(text: str) -> str:
    """Return a best-effort Kimeru dialect label or ``unknown``."""

    match = _best_match(text)
    if match is None:
        return "unknown"
    return match.dialect


def detect_kimeru_dialect_details(text: str) -> dict[str, Any]:
    match = _best_match(text)
    if match is None:
        return {"dialect": "unknown", "score": 0, "matched_terms": []}
    return match.to_dict()


__all__ = ["detect_kimeru_dialect", "detect_kimeru_dialect_details", "DialectMatch"]
