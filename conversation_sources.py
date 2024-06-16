"""Helpers for conversation sources and imported transcript storage."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from config import CONFIG_DIR


SOURCE_KIND_CHANNEL = "channel"
SOURCE_KIND_TRANSCRIPT = "transcript"

_SEPARATOR_RE = re.compile(r"^[\-=_*]{3,}$")
_TIMESTAMP_RE = re.compile(
    r"^(?:\[(?P<bracket>[^\]]+)\]|\((?P<paren>[^)]+)\)|(?P<bare>\d{1,2}:\d{2}(?::\d{2})?))(?:\s+|$)(?P<rest>.*)$"
)
_CUE_TIMESTAMP_RE = re.compile(
    r"^(?P<start>\d{1,2}:\d{2}(?::\d{2})?[.,]\d{3}|\d{1,2}:\d{2}(?::\d{2})?)\s*-->\s*"
    r"(?P<end>\d{1,2}:\d{2}(?::\d{2})?[.,]\d{3}|\d{1,2}:\d{2}(?::\d{2})?)(?:\s+.*)?$"
)
_SPEAKER_RE = re.compile(r"^(?P<speaker>[A-Za-z0-9][A-Za-z0-9 _.-]{0,79})[:\-]\s+(?P<text>.+)$")
_JSON_TEXT_KEYS = ("text", "content", "message", "body", "utterance", "caption")
_JSON_SPEAKER_KEYS = ("speaker", "author", "name", "user", "username", "display_name", "from")
_JSON_TIMESTAMP_KEYS = ("timestamp", "time", "ts", "created_at", "date")


def normalize_title(title: str | None) -> str:
    cleaned = re.sub(r"\s+", " ", (title or "").strip())
    return cleaned or "Imported transcript"


def summarize_text(text: str, limit: int = 160) -> str:
    compact = re.sub(r"\s+", " ", (text or "")).strip()
    if len(compact) <= limit:
        return compact
    return compact[: max(0, limit - 3)].rstrip() + "..."


@dataclass(slots=True)
class TranscriptLine:
    id: int
    text: str
    speaker: str | None = None
    timestamp: str | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "text": self.text,
            "speaker": self.speaker,
            "timestamp": self.timestamp,
        }

    @classmethod
    def from_dict(cls, payload: dict[str, object]) -> "TranscriptLine":
        raw_id = payload.get("id")
        raw_text = payload.get("text")
        if not isinstance(raw_id, int) or not isinstance(raw_text, str):
            raise ValueError("Transcript line payload is invalid.")

        speaker = payload.get("speaker")
        timestamp = payload.get("timestamp")

        return cls(
            id=raw_id,
            text=raw_text,
            speaker=speaker if isinstance(speaker, str) and speaker else None,
            timestamp=timestamp if isinstance(timestamp, str) and timestamp else None,
        )


@dataclass(slots=True)
class ImportedTranscriptSource:
    id: str
    title: str
    created_at: str
    raw_text: str
    lines: list[TranscriptLine] = field(default_factory=list)
    last_message: str = ""
    last_message_id: int | None = None
    kind: str = SOURCE_KIND_TRANSCRIPT
    username: str | None = None

    @property
    def meta(self) -> dict[str, object]:
        return {
            "id": self.id,
            "title": self.title,
            "username": self.username,
            "kind": self.kind,
            "last_message": self.last_message,
            "last_message_id": self.last_message_id,
            "created_at": self.created_at,
        }

    def to_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "title": self.title,
            "kind": self.kind,
            "created_at": self.created_at,
            "raw_text": self.raw_text,
            "last_message": self.last_message,
            "last_message_id": self.last_message_id,
            "username": self.username,
            "lines": [line.to_dict() for line in self.lines],
        }

    @classmethod
    def from_dict(cls, payload: dict[str, object]) -> "ImportedTranscriptSource":
        raw_id = payload.get("id")
        raw_title = payload.get("title")
        raw_created_at = payload.get("created_at")
        raw_text = payload.get("raw_text", "")

        if not isinstance(raw_id, str) or not raw_id.strip():
            raise ValueError("Imported transcript source is missing an id.")
        if not isinstance(raw_title, str) or not raw_title.strip():
            raise ValueError("Imported transcript source is missing a title.")
        if not isinstance(raw_created_at, str) or not raw_created_at.strip():
            raw_created_at = datetime.now(timezone.utc).isoformat()
        if not isinstance(raw_text, str):
            raw_text = ""

        raw_lines = payload.get("lines", [])
        lines: list[TranscriptLine] = []
        if isinstance(raw_lines, list):
            for item in raw_lines:
                if isinstance(item, dict):
                    try:
                        lines.append(TranscriptLine.from_dict(item))
                    except ValueError:
                        continue

        last_message = payload.get("last_message", "")
        if not isinstance(last_message, str):
            last_message = ""

        last_message_id = payload.get("last_message_id")
        if not isinstance(last_message_id, int):
            last_message_id = lines[-1].id if lines else None

        username = payload.get("username")

        return cls(
            id=raw_id.strip(),
            title=normalize_title(raw_title),
            created_at=raw_created_at,
            raw_text=raw_text,
            lines=lines,
            last_message=last_message or summarize_text(_preview_text(lines, raw_text)),
            last_message_id=last_message_id,
            username=username if isinstance(username, str) and username else None,
        )


def _preview_text(lines: list[TranscriptLine], raw_text: str) -> str:
    for line in lines:
        if line.text.strip():
            prefix = []
            if line.timestamp:
                prefix.append(line.timestamp)
            if line.speaker:
                prefix.append(f"{line.speaker}:")
            if prefix:
                return " ".join(prefix + [line.text])
            return line.text
    return raw_text


def _source_id(title: str, raw_text: str) -> str:
    digest = hashlib.sha1(f"{title}\n{raw_text}".encode("utf-8")).hexdigest()[:12]
    return f"transcript:{digest}"


def _split_transcript_line(line: str) -> tuple[str | None, str | None, str]:
    timestamp = None
    remainder = line

    timestamp_match = _TIMESTAMP_RE.match(line)
    if timestamp_match:
        timestamp = (
            timestamp_match.group("bracket")
            or timestamp_match.group("paren")
            or timestamp_match.group("bare")
        )
        remainder = timestamp_match.group("rest").strip()

    speaker = None
    text = remainder
    speaker_match = _SPEAKER_RE.match(remainder)
    if speaker_match and "://" not in remainder:
        speaker = speaker_match.group("speaker").strip()
        text = speaker_match.group("text").strip()

    return timestamp, speaker, text.strip()


def _coerce_scalar_text(value: object) -> str | None:
    if isinstance(value, str):
        cleaned = value.strip()
        return cleaned or None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    return None


def _json_field(payload: dict[str, object], keys: tuple[str, ...]) -> str | None:
    for key in keys:
        value = _coerce_scalar_text(payload.get(key))
        if value:
            return value
    return None


def _append_transcript_line(
    lines: list[TranscriptLine],
    text: str,
    speaker: str | None = None,
    timestamp: str | None = None,
) -> None:
    cleaned = re.sub(r"\s+", " ", text).strip()
    if not cleaned:
        return

    lines.append(
        TranscriptLine(
            id=len(lines) + 1,
            text=cleaned,
            speaker=_coerce_scalar_text(speaker),
            timestamp=_coerce_scalar_text(timestamp),
        )
    )


def _json_entry_from_payload(
    payload: dict[str, object],
    allow_plain_text: bool = False,
) -> TranscriptLine | None:
    text = _json_field(payload, _JSON_TEXT_KEYS)
    if not text:
        return None

    speaker = _json_field(payload, _JSON_SPEAKER_KEYS)
    timestamp = _json_field(payload, _JSON_TIMESTAMP_KEYS)
    has_nested_values = any(isinstance(value, (dict, list)) for value in payload.values())

    if speaker or timestamp or (allow_plain_text and not has_nested_values):
        return TranscriptLine(id=0, text=text, speaker=speaker, timestamp=timestamp)

    return None


def _collect_json_transcript_lines(
    payload: object,
    lines: list[TranscriptLine],
    allow_plain_text: bool = False,
) -> None:
    if isinstance(payload, list):
        for item in payload:
            if isinstance(item, dict):
                entry = _json_entry_from_payload(item, allow_plain_text=True)
                if entry is not None:
                    _append_transcript_line(lines, entry.text, entry.speaker, entry.timestamp)
                else:
                    _collect_json_transcript_lines(item, lines, allow_plain_text=False)
            elif isinstance(item, str):
                _append_transcript_line(lines, item)
        return

    if not isinstance(payload, dict):
        return

    entry = _json_entry_from_payload(payload, allow_plain_text=allow_plain_text)
    if entry is not None:
        _append_transcript_line(lines, entry.text, entry.speaker, entry.timestamp)
        return

    for value in payload.values():
        if isinstance(value, (dict, list)):
            _collect_json_transcript_lines(value, lines, allow_plain_text=False)


def _parse_json_transcript_lines(raw_text: str) -> list[TranscriptLine]:
    try:
        payload = json.loads(raw_text)
    except json.JSONDecodeError:
        return []

    lines: list[TranscriptLine] = []
    if isinstance(payload, str):
        _append_transcript_line(lines, payload)
        return lines

    _collect_json_transcript_lines(payload, lines)
    return lines


def _parse_cue_transcript_lines(raw_text: str) -> list[TranscriptLine]:
    lines: list[TranscriptLine] = []

    for block in re.split(r"\n\s*\n+", raw_text.strip()):
        block_lines = [re.sub(r"\s+", " ", line).strip() for line in block.splitlines() if line.strip()]
        if not block_lines:
            continue

        if block_lines[0].upper() == "WEBVTT":
            block_lines = block_lines[1:]
            if not block_lines:
                continue

        if block_lines[0].isdigit():
            block_lines = block_lines[1:]
        if not block_lines:
            continue

        timestamp_index = None
        timestamp_match = None
        for index, candidate in enumerate(block_lines[:2]):
            match = _CUE_TIMESTAMP_RE.match(candidate)
            if match:
                timestamp_index = index
                timestamp_match = match
                break

        if timestamp_index is None or timestamp_match is None:
            continue

        cue_text = " ".join(block_lines[timestamp_index + 1 :]).strip()
        if not cue_text:
            continue

        _, speaker, text = _split_transcript_line(cue_text)
        _append_transcript_line(lines, text, speaker=speaker, timestamp=timestamp_match.group("start"))

    return lines


def _parse_plain_transcript_lines(raw_text: str) -> list[TranscriptLine]:
    lines: list[TranscriptLine] = []

    for raw_line in (raw_text or "").splitlines():
        cleaned = re.sub(r"\s+", " ", raw_line).strip()
        if not cleaned or _SEPARATOR_RE.match(cleaned):
            continue

        timestamp, speaker, text = _split_transcript_line(cleaned)
        if not text:
            continue

        _append_transcript_line(lines, text, speaker=speaker, timestamp=timestamp)

    return lines


def parse_transcript_lines(raw_text: str) -> list[TranscriptLine]:
    cleaned_text = (raw_text or "").strip()
    if not cleaned_text:
        return []

    json_lines = _parse_json_transcript_lines(cleaned_text)
    if json_lines:
        return json_lines

    cue_lines = _parse_cue_transcript_lines(cleaned_text)
    if cue_lines:
        return cue_lines

    return _parse_plain_transcript_lines(cleaned_text)


def build_imported_transcript(title: str, raw_text: str) -> ImportedTranscriptSource:
    normalized_title = normalize_title(title)
    cleaned_text = (raw_text or "").strip()
    lines = parse_transcript_lines(cleaned_text)
    source_id = _source_id(normalized_title, cleaned_text)
    preview = summarize_text(_preview_text(lines, cleaned_text))

    return ImportedTranscriptSource(
        id=source_id,
        title=normalized_title,
        created_at=datetime.now(timezone.utc).isoformat(),
        raw_text=cleaned_text,
        lines=lines,
        last_message=preview,
        last_message_id=lines[-1].id if lines else None,
    )


class ImportedSourceStore:
    """Persist imported transcript sources under the local config directory."""

    def __init__(self, path: Path | None = None):
        self._path = Path(path) if path is not None else Path(CONFIG_DIR) / "conversation_sources.json"

    def load(self) -> dict[str, ImportedTranscriptSource]:
        if not self._path.exists():
            return {}

        try:
            payload = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}

        if not isinstance(payload, dict):
            return {}

        sources: dict[str, ImportedTranscriptSource] = {}
        for source_id, raw_source in payload.items():
            if not isinstance(source_id, str) or not isinstance(raw_source, dict):
                continue

            try:
                source = ImportedTranscriptSource.from_dict(raw_source)
            except ValueError:
                continue

            sources[source.id] = source

        return sources

    def save(self, sources: dict[str, ImportedTranscriptSource]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        serializable = {
            source_id: source.to_dict()
            for source_id, source in sources.items()
        }
        self._path.write_text(
            json.dumps(serializable, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
