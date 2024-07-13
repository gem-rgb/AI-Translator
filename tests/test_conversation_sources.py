from __future__ import annotations

import json
import unittest
from pathlib import Path

import config as config_module
from conversation_sources import (
    ImportedSourceStore,
    build_imported_transcript,
    normalize_title,
    parse_transcript_lines,
    summarize_text,
)


class TranscriptParsingTests(unittest.TestCase):
    def test_parse_transcript_lines_extracts_speaker_and_timestamp(self) -> None:
        lines = parse_transcript_lines(
            """
            [09:31] Amina: Hello there

            ---
            09:32 Omar: Good morning
            """
        )

        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[0].timestamp, "09:31")
        self.assertEqual(lines[0].speaker, "Amina")
        self.assertEqual(lines[0].text, "Hello there")
        self.assertEqual(lines[1].timestamp, "09:32")
        self.assertEqual(lines[1].speaker, "Omar")
        self.assertEqual(lines[1].text, "Good morning")

    def test_parse_transcript_lines_extracts_srt_cues(self) -> None:
        lines = parse_transcript_lines(
            """
            WEBVTT

            1
            00:00:01,000 --> 00:00:04,000 align:start position:0%
            Amina: Welcome everyone

            2
            00:00:05,000 --> 00:00:06,500
            Omar: Thanks for joining
            """
        )

        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[0].timestamp, "00:00:01,000")
        self.assertEqual(lines[0].speaker, "Amina")
        self.assertEqual(lines[0].text, "Welcome everyone")
        self.assertEqual(lines[1].timestamp, "00:00:05,000")
        self.assertEqual(lines[1].speaker, "Omar")
        self.assertEqual(lines[1].text, "Thanks for joining")

    def test_build_imported_transcript_uses_first_meaningful_line_for_preview(self) -> None:
        source = build_imported_transcript(
            "  Team sync  ",
            "\n\n[08:10] Alex: First update\n[08:11] Sam: Second update",
        )

        self.assertEqual(source.title, "Team sync")
        self.assertEqual(source.kind, "transcript")
        self.assertEqual(source.lines[0].speaker, "Alex")
        self.assertTrue(source.id.startswith("transcript:"))
        self.assertEqual(source.last_message, "08:10 Alex: First update")

    def test_build_imported_transcript_supports_structured_json_messages(self) -> None:
        source = build_imported_transcript(
            "JSON export",
            json.dumps(
                {
                    "messages": [
                        {
                            "timestamp": "09:31",
                            "speaker": "Amina",
                            "text": "Hello there",
                        },
                        {
                            "timestamp": "09:32",
                            "speaker": "Omar",
                            "text": "Good morning",
                        },
                    ]
                }
            ),
        )

        self.assertEqual(len(source.lines), 2)
        self.assertEqual(source.lines[0].speaker, "Amina")
        self.assertEqual(source.lines[0].timestamp, "09:31")
        self.assertEqual(source.lines[0].text, "Hello there")
        self.assertEqual(source.last_message, "09:31 Amina: Hello there")


class ImportedSourceStoreTests(unittest.TestCase):
    def test_store_round_trip_preserves_imported_sources(self) -> None:
        source = build_imported_transcript("Panel notes", "Amina: Opening\nOmar: Response")

        storage_path = Path(__file__).resolve().parent / "_conversation_sources_roundtrip.json"
        if storage_path.exists():
            storage_path.unlink()

        try:
            store = ImportedSourceStore(storage_path)
            store.save({source.id: source})

            loaded = store.load()
        finally:
            if storage_path.exists():
                storage_path.unlink()

        self.assertIn(source.id, loaded)
        restored = loaded[source.id]
        self.assertEqual(restored.title, source.title)
        self.assertEqual(restored.lines[0].text, "Opening")
        self.assertEqual(restored.lines[1].speaker, "Omar")


class TextHelpersTests(unittest.TestCase):
    def test_normalize_title_and_summary(self) -> None:
        self.assertEqual(normalize_title("   "), "Imported transcript")
        self.assertEqual(normalize_title("  Sales review "), "Sales review")
        self.assertEqual(summarize_text("x" * 200), "x" * 157 + "...")


class ConfigMigrationTests(unittest.TestCase):
    def test_legacy_selected_channel_migrates_to_selected_source(self) -> None:
        original_config_file = config_module.CONFIG_FILE
        original_config_dir = config_module.CONFIG_DIR
        temp_dir = Path(__file__).resolve().parent / "_config_migration"
        temp_dir.mkdir(exist_ok=True)
        temp_file = temp_dir / "settings.json"

        temp_file.write_text(
            json.dumps(
                {
                    "telegram_selected_channel": "transcript:abc123",
                    "telegram_api_id": "",
                }
            ),
            encoding="utf-8",
        )

        try:
            config_module.CONFIG_DIR = str(temp_dir)
            config_module.CONFIG_FILE = str(temp_file)
            fresh = config_module.Config()
        finally:
            config_module.CONFIG_DIR = original_config_dir
            config_module.CONFIG_FILE = original_config_file
            if temp_file.exists():
                temp_file.unlink()
            if temp_dir.exists():
                temp_dir.rmdir()

        self.assertEqual(fresh.get("selected_source_id"), "transcript:abc123")
        self.assertEqual(fresh.get("telegram_selected_channel"), "transcript:abc123")


if __name__ == "__main__":
    unittest.main()
