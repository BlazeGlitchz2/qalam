"""Unit tests for qalam.bidi."""

from __future__ import annotations

import unittest

from qalam.bidi import check_bidi_safety, has_rtl_characters, isolate_ltr_tokens, profile_scripts


class TestBidi(unittest.TestCase):
    def test_profile_scripts_mena_and_africa(self) -> None:
        text = "مرحبا ⵜⴰⵎⴰⵣⵉⵖⵜ ሰላም hello"
        scripts = profile_scripts(text)
        self.assertIn("Arabic", scripts)
        self.assertIn("Tifinagh", scripts)
        self.assertIn("Ethiopic", scripts)
        self.assertIn("Latin", scripts)

    def test_has_rtl_characters(self) -> None:
        self.assertTrue(has_rtl_characters("السلام عليكم"))
        self.assertFalse(has_rtl_characters("Habari za asubuhi"))
        self.assertFalse(has_rtl_characters("ሰላም ለሁላችሁ"))  # Ethiopic is LTR

    def test_detects_dangerous_override_and_unclosed_embedding(self) -> None:
        report = check_bidi_safety("user = 'admin\u202e!'")
        codes = {f.code for f in report.findings}
        self.assertFalse(report.is_safe)
        self.assertIn("BIDI_OVERRIDE", codes)
        self.assertIn("BIDI_UNCLOSED_EMBEDDING", codes)

    def test_detects_unmatched_pdi_and_pdf(self) -> None:
        report = check_bidi_safety("abc\u2069def\u202c")
        codes = {f.code for f in report.findings}
        self.assertIn("BIDI_UNMATCHED_PDI", codes)
        self.assertIn("BIDI_UNMATCHED_PDF", codes)

    def test_detects_and_isolates_ltr_tokens_in_rtl(self) -> None:
        raw = "اتصل على +212-600-000000 أو زر https://example.org لـ {user}"
        report = check_bidi_safety(raw)
        self.assertFalse(report.is_safe)
        snippets = {f.snippet for f in report.findings}
        self.assertEqual(snippets, {"+212-600-000000", "https://example.org", "{user}"})

        isolated = isolate_ltr_tokens(raw)
        self.assertIn("\u2066+212-600-000000\u2069", isolated)
        self.assertIn("\u2066https://example.org\u2069", isolated)
        self.assertIn("\u2066{user}\u2069", isolated)

        recheck = check_bidi_safety(isolated)
        self.assertTrue(recheck.is_safe)

    def test_isolate_idempotent_and_fsi_mode(self) -> None:
        raw = "البريد help@example.org"
        once = isolate_ltr_tokens(raw, use_fsi=True)
        twice = isolate_ltr_tokens(once, use_fsi=True)
        self.assertEqual(once, "البريد \u2068help@example.org\u2069")
        self.assertEqual(once, twice)

    def test_pure_ltr_unchanged_by_isolate(self) -> None:
        raw = "Call +254-700-000000 or visit https://example.org"
        self.assertEqual(isolate_ltr_tokens(raw), raw)
        self.assertTrue(check_bidi_safety(raw).is_safe)


if __name__ == "__main__":
    unittest.main()
