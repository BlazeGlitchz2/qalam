"""Unit tests for qalam.script_qa (Ethiopic and Amazigh/Tifinagh QA rules)."""

from __future__ import annotations

import unittest

from qalam.script_qa import audit_ethiopic_text, audit_script_qa, audit_tifinagh_text


class TestScriptQa(unittest.TestCase):
    def test_clean_ethiopic_text_passes(self) -> None:
        text = "ሰላም፣ እንዴት ነህ? ዛሬ 3.5 ኪሎ ሜትር ተጉዘናል። https://example.org {user}"
        self.assertEqual(audit_ethiopic_text(text, lang="am"), [])
        self.assertEqual(audit_script_qa(text, lang="am"), [])

    def test_ethiopic_orphan_combining_mark_and_spacing(self) -> None:
        orphan = audit_ethiopic_text("\u135fሰላም")
        self.assertEqual({f.code for f in orphan}, {"ETHIOPIC_ORPHAN_COMBINING_MARK"})

        spacing = audit_ethiopic_text("ሰላም ።እንዴት ነህ")
        self.assertEqual(len(spacing), 2)
        self.assertTrue(all(f.code == "ETHIOPIC_PUNCTUATION_SPACING" for f in spacing))

    def test_ethiopic_mixed_punctuation_numerals_and_direction(self) -> None:
        mixed_punct = audit_ethiopic_text("ሰላም፣ እንዴት ነህ.")
        self.assertIn("ETHIOPIC_MIXED_PUNCTUATION", {f.code for f in mixed_punct})

        mixed_num = audit_ethiopic_text("ቁጥር ፩ እና 2")
        self.assertIn("ETHIOPIC_MIXED_NUMERALS", {f.code for f in mixed_num})

        rtl_mark = audit_ethiopic_text("ሰላም\u200f ለሁላችሁ")
        self.assertIn("ETHIOPIC_SCRIPT_DIRECTION_MISMATCH", {f.code for f in rtl_mark})

    def test_ethiopic_mixed_script_token_and_expected_script(self) -> None:
        corrupted = audit_ethiopic_text("ሰላm ለሁላችሁ")
        self.assertIn("MIXED_SCRIPT_TOKEN", {f.code for f in corrupted})

        # Hyphenated compound or placeholder must not trigger MIXED_SCRIPT_TOKEN
        clean = audit_ethiopic_text("የ-COVID-19 መረጃ ለ{user}")
        self.assertEqual(clean, [])

        latin_only = audit_ethiopic_text("Please wait", lang="am")
        self.assertIn("EXPECTED_ETHIOPIC_SCRIPT", {f.code for f in latin_only})

        # All-caps acronym should not falsely trigger EXPECTED_ETHIOPIC_SCRIPT
        self.assertEqual(audit_ethiopic_text("PDF", lang="am"), [])

    def test_clean_tifinagh_text_passes(self) -> None:
        # Valid labialization (ⵯ) after consonant and valid joiner (⵿) between consonants
        text = "ⵜⴰⵎⴰⵣⵉⵖⵜ ⴰⴳⵯⵎⴰ ⵜ\u2d7fⵎ 2026 {name}"
        self.assertEqual(audit_tifinagh_text(text, lang="zgh"), [])
        self.assertEqual(audit_script_qa(text, lang="zgh"), [])

    def test_tifinagh_modifier_joiner_and_unassigned_errors(self) -> None:
        dangling_lab = audit_tifinagh_text("\u2d6fⴰⵎⴰⵣⵉⵖ")
        self.assertIn("TIFINAGH_DANGLING_LABIALIZATION", {f.code for f in dangling_lab})

        bad_joiner_end = audit_tifinagh_text("ⵜⴰⵎⴰⵣⵉⵖⵜ\u2d7f")
        self.assertIn("TIFINAGH_INVALID_JOINER", {f.code for f in bad_joiner_end})

        bad_joiner_start = audit_tifinagh_text("\u2d7fⵜⴰⵎ")
        self.assertIn("TIFINAGH_INVALID_JOINER", {f.code for f in bad_joiner_start})

        unassigned = audit_tifinagh_text("ⵜⴰⵎ\u2d68")
        self.assertIn("TIFINAGH_UNASSIGNED_CODEPOINT", {f.code for f in unassigned})

    def test_tifinagh_direction_mixed_token_and_expected_script(self) -> None:
        rtl_mark = audit_tifinagh_text("ⵜⴰⵎⴰⵣⵉⵖⵜ\u200f")
        self.assertIn("TIFINAGH_SCRIPT_DIRECTION_MISMATCH", {f.code for f in rtl_mark})

        mixed = audit_tifinagh_text("ⵜaⵎⴰⵣⵉⵖⵜ")
        self.assertIn("MIXED_SCRIPT_TOKEN", {f.code for f in mixed})

        latin_only = audit_tifinagh_text("Welcome home", lang="zgh")
        self.assertIn("EXPECTED_TIFINAGH_SCRIPT", {f.code for f in latin_only})

        # Central Atlas Tamazight (tzm) may use Latin script legitimately
        self.assertEqual(audit_tifinagh_text("Azul fellawen", lang="tzm"), [])


if __name__ == "__main__":
    unittest.main()
