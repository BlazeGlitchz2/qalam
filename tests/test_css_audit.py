"""Unit tests for qalam.css_audit."""

from __future__ import annotations

import unittest

from qalam.css_audit import audit_css, audit_html_markup


class TestCssAudit(unittest.TestCase):
    def test_flags_physical_properties_and_values(self) -> None:
        css = """
        .card {
            margin-left: 1rem;
            padding-inline-start: 8px;
            border-top-right-radius: 4px;
            text-align: right !important;
            float: left;
        }
        /* margin-right: 2rem; */
        """
        findings = audit_css(css, filename="card.css")
        self.assertEqual(len(findings), 4)
        self.assertEqual(findings[0].line, 3)
        self.assertIn("margin-inline-start", findings[0].suggestion)
        self.assertIn("border-start-end-radius", findings[1].suggestion)
        self.assertIn("text-align: end", findings[2].suggestion)
        self.assertIn("float: inline-start", findings[3].suggestion)

    def test_clean_logical_css(self) -> None:
        css = """
        .card {
            margin-inline-start: 1rem;
            padding-inline: 1rem;
            inset-inline-end: 0;
            text-align: start;
        }
        """
        self.assertEqual(audit_css(css), [])

    def test_html_root_lang_and_dir_checks(self) -> None:
        self.assertEqual(audit_html_markup('<html lang="ar" dir="rtl"><body></body></html>'), [])
        self.assertEqual(audit_html_markup('<html lang="en"><body></body></html>'), [])

        missing_dir = audit_html_markup('<html lang="ar-MA"></html>')
        self.assertEqual([f.code for f in missing_dir], ["HTML_MISSING_RTL_DIR"])

        wrong_dir = audit_html_markup('<html lang="fa" dir="ltr"></html>')
        self.assertEqual([f.code for f in wrong_dir], ["HTML_MISMATCHED_DIR"])

        missing_lang = audit_html_markup("<html><body></body></html>")
        self.assertEqual([f.code for f in missing_lang], ["HTML_MISSING_LANG"])


if __name__ == "__main__":
    unittest.main()
