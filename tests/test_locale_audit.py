"""Unit tests for qalam.locale_audit."""

from __future__ import annotations

import unittest

from qalam.locale_audit import audit_locale_pair, extract_placeholders, flatten_messages


class TestLocaleAudit(unittest.TestCase):
    def test_flatten_and_placeholders(self) -> None:
        flat = flatten_messages({"auth": {"welcome": "Hello {name}"}})
        self.assertEqual(flat, {"auth.welcome": "Hello {name}"})
        self.assertEqual(
            extract_placeholders("Hi {{user}}, {count} items (%s)"),
            {"{{user}}", "{count}", "%s"},
        )

    def test_passing_arabic_bundle(self) -> None:
        source = {"greeting": "Hello {name}", "count": "2026"}
        target = {
            "greeting": "مرحبا {name}",
            "count": "2026",
            "items": {
                "zero": "لا توجد عناصر",
                "one": "عنصر واحد",
                "two": "عنصران",
                "few": "{n} عناصر",
                "many": "{n} عنصرًا",
                "other": "{n} عنصر",
            },
        }
        self.assertEqual(audit_locale_pair(source, target, target_lang="ar"), [])

    def test_flags_missing_empty_mismatch_mixed_digits_and_plurals(self) -> None:
        source = {
            "missing": "Missing key",
            "empty": "Empty key",
            "greet": "Hello {name}",
            "a": "1",
            "b": "2",
        }
        target = {
            "empty": "   ",
            "greet": "مرحبا {username}",
            "a": "1",
            "b": "٢",
            "items": {"one": "عنصر", "other": "عناصر"},
        }
        findings = audit_locale_pair(source, target, target_lang="ar")
        codes = {f.code for f in findings}
        self.assertIn("I18N_MISSING_KEY", codes)
        self.assertIn("I18N_EMPTY_VALUE", codes)
        self.assertIn("I18N_PLACEHOLDER_MISMATCH", codes)
        self.assertIn("I18N_MIXED_DIGITS", codes)
        self.assertIn("I18N_INCOMPLETE_ARABIC_PLURALS", codes)


if __name__ == "__main__":
    unittest.main()
