from __future__ import annotations

import tempfile
from pathlib import Path
from unittest import TestCase

from dialect_engine import detect_kimeru_dialect
from intent_detector import detect_intent
from multi_engine import select_best_translation
from safety_filter import cultural_filter
from translation_memory import TranslationMemoryStore
from user_profile import UserLanguageProfile


class AdaptiveTranslationTests(TestCase):
    def test_dialect_detection_is_conservative(self):
        self.assertEqual(detect_kimeru_dialect("hello world"), "unknown")
        self.assertIn(
            detect_kimeru_dialect("nĩwe ũrĩa mũciĩ rĩu"),
            {"imenti", "unknown"},
        )

    def test_intent_detector_distinguishes_question_and_polite_tone(self):
        question = detect_intent("Please, unaweza kunisaidia?")
        self.assertEqual(question["type"], "question")
        self.assertIn(question["emotion"], {"polite", "neutral", "urgent"})

    def test_safety_filter_flags_harmful_language(self):
        filtered = cultural_filter("You are stupid and I will kill myself.")
        self.assertFalse(filtered["safe"])
        self.assertIn(filtered["action"], {"review", "block"})

    def test_translation_memory_fuzzy_lookup(self):
        tmpdir = Path(tempfile.mkdtemp())
        store = TranslationMemoryStore(path=tmpdir / "memory.json", max_entries=8)
        store.remember(
            "Nĩtwathire hamwe",
            "Tumeenda pamoja",
            source_lang="mer",
            target_lang="sw",
            dialect="imenti",
            style="neutral",
            domain="general",
            confidence=0.96,
        )
        matches = store.lookup_similar("Nĩtwathire hamwe", source_lang="mer", target_lang="sw")
        self.assertTrue(matches)
        self.assertGreaterEqual(matches[0]["score"], 0.94)

    def test_user_profile_updates_tone_and_memory(self):
        tmpdir = Path(tempfile.mkdtemp())
        profile = UserLanguageProfile("tester", path=tmpdir / "profile.json")
        profile.observe_usage(
            "Tafadhali tusaidie sasa",
            translated_text="Tafadhali tusaidie sasa",
            tone="polite",
            domain="general",
        )
        snapshot = profile.snapshot()
        self.assertEqual(snapshot.preferred_tone, "polite")
        self.assertGreaterEqual(snapshot.translation_memory_size, 1)

    def test_multi_engine_consensus_ranking(self):
        payload = select_best_translation(
            [
                {"provider": "google", "translation": "Tumeenda pamoja."},
                {"provider": "mymemory", "translation": "Tumeenda pamoja"},
                {"provider": "openai", "translation": "Tumeenda pamoja."},
            ],
            original_text="Nĩtwathire hamwe",
            style="neutral",
            domain="general",
        )
        self.assertEqual(payload["translation"], "Tumeenda pamoja.")
        self.assertGreater(payload["confidence"], 0.0)
