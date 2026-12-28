"""Unit tests for qalam.locale_audit."""

from __future__ import annotations

import unittest
from decimal import Decimal

from qalam.locale_audit import (
    audit_locale_pair,
    audit_po_catalog,
    audit_po_text,
    check_plural_groups,
    extract_placeholders,
    flatten_messages,
    get_cldr_plural_forms,
    parse_po,
    select_plural_category,
)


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

    def test_cldr_plural_forms_for_french_swahili_amharic_amazigh(self) -> None:
        self.assertEqual(get_cldr_plural_forms("fr-FR"), ("one", "many", "other"))
        self.assertEqual(get_cldr_plural_forms("sw_KE"), ("one", "other"))
        self.assertEqual(get_cldr_plural_forms("am"), ("one", "other"))
        self.assertEqual(get_cldr_plural_forms("zgh"), ("one", "other"))

        # French requires one, many, other
        fr_missing = check_plural_groups(
            {"files": {"one": "{n} fichier", "other": "{n} fichiers"}},
            target_lang="fr",
        )
        self.assertEqual([f.code for f in fr_missing], ["I18N_INCOMPLETE_PLURALS"])
        self.assertIn("many", fr_missing[0].message)

        fr_ok = check_plural_groups(
            {
                "files": {
                    "one": "{n} fichier",
                    "many": "{n} de fichiers",
                    "other": "{n} fichiers",
                }
            },
            target_lang="fr-CA",
        )
        self.assertEqual(fr_ok, [])

        # Swahili flags missing 'other' and unexpected Arabic-style 'few'/'two'
        sw_findings = check_plural_groups(
            {"days": {"one": "siku {n}", "few": "siku {n}"}},
            target_lang="sw",
        )
        self.assertEqual(
            {f.code for f in sw_findings},
            {"I18N_INCOMPLETE_PLURALS", "I18N_UNEXPECTED_PLURAL_FORM"},
        )

    def test_select_plural_category_cldr_rules(self) -> None:
        # Arabic
        self.assertEqual(select_plural_category(0, "ar"), "zero")
        self.assertEqual(select_plural_category(1, "ar"), "one")
        self.assertEqual(select_plural_category(2, "ar"), "two")
        self.assertEqual(select_plural_category(5, "ar"), "few")
        self.assertEqual(select_plural_category(15, "ar"), "many")
        self.assertEqual(select_plural_category(100, "ar"), "other")
        self.assertEqual(select_plural_category("3.5", "ar"), "other")

        # French (0 and 1 -> one; 1_000_000 -> many; 1000000.0 -> other)
        self.assertEqual(select_plural_category(0, "fr"), "one")
        self.assertEqual(select_plural_category("1.5", "fr"), "one")
        self.assertEqual(select_plural_category(2, "fr"), "other")
        self.assertEqual(select_plural_category(1_000_000, "fr"), "many")
        self.assertEqual(select_plural_category(Decimal("1000000.0"), "fr"), "other")

        # Swahili (only integer 1 with v=0 -> one)
        self.assertEqual(select_plural_category(0, "sw"), "other")
        self.assertEqual(select_plural_category(1, "sw"), "one")
        self.assertEqual(select_plural_category("1.0", "sw"), "other")
        self.assertEqual(select_plural_category(2, "sw"), "other")

        # Amharic, Tigrinya, Tamazight (tzm / zgh), Yoruba
        self.assertEqual(select_plural_category(0, "am"), "one")
        self.assertEqual(select_plural_category(1, "am"), "one")
        self.assertEqual(select_plural_category(2, "am"), "other")
        self.assertEqual(select_plural_category("0.5", "ti"), "other")
        self.assertEqual(select_plural_category(15, "tzm"), "one")
        self.assertEqual(select_plural_category(5, "tzm"), "other")
        self.assertEqual(select_plural_category(15, "zgh"), "other")
        self.assertEqual(select_plural_category(1, "yo"), "other")

        with self.assertRaises(ValueError):
            select_plural_category(1, "xx-unknown")
        with self.assertRaises(ValueError):
            select_plural_category("not-a-number", "sw")

    def test_audit_locale_pair_runs_script_qa_and_plural_leaf_checks(self) -> None:
        source = {"welcome": "Welcome"}
        target = {
            "welcome": "ሰላm",
            "days": {"one": "ቀን {n}", "other": "   "},
        }
        findings = audit_locale_pair(source, target, target_lang="am")
        codes = {f.code for f in findings}
        self.assertIn("MIXED_SCRIPT_TOKEN", codes)
        self.assertIn("I18N_EMPTY_VALUE", codes)

    def test_parse_and_audit_po_catalog(self) -> None:
        po_text = """
msgid ""
msgstr ""
"Language: ar\\n"
"Plural-Forms: nplurals=6; plural=0;\\n"

#, fuzzy
msgctxt "nav"
msgid "Welcome {user}"
msgstr "مرحبا {name}"

#~ msgid "Obsolete entry"
#~ msgstr "قديم"

msgid "1 alert"
msgid_plural "{n} alerts"
msgstr[0] "لا تنبيهات"
msgstr[1] "تنبيه واحد"
"""
        catalog = parse_po(po_text)
        self.assertEqual(catalog.headers["Language"], "ar")
        self.assertEqual(len(catalog.entries), 2)
        self.assertEqual(catalog.entries[0].key, "nav::Welcome {user}")
        self.assertEqual(catalog.entries[0].flags, ("fuzzy",))

        findings = audit_po_catalog(catalog)
        codes = {f.code for f in findings}
        self.assertIn("I18N_FUZZY_TRANSLATION", codes)
        self.assertIn("I18N_PLACEHOLDER_MISMATCH", codes)
        self.assertIn("I18N_INCOMPLETE_ARABIC_PLURALS", codes)

    def test_audit_po_text_detects_nplurals_and_missing_source_keys(self) -> None:
        source_pot = """
msgid "Clinic"
msgstr ""

msgid "Pharmacy"
msgstr ""
"""
        target_po = """
msgid ""
msgstr ""
"Language: fr\\n"
"Plural-Forms: nplurals=2; plural=(n > 1);\\n"

msgid "Clinic"
msgstr "Clinique"
"""
        findings = audit_po_text(target_po, source_text=source_pot)
        codes = {f.code for f in findings}
        self.assertIn("I18N_INCOMPLETE_PLURALS", codes)
        self.assertIn("I18N_MISSING_KEY", codes)

        with self.assertRaises(ValueError):
            parse_po('msgid "broken\n')


if __name__ == "__main__":
    unittest.main()
