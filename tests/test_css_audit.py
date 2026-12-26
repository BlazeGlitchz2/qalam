"""Unit tests for qalam.css_audit."""

from __future__ import annotations

import unittest

from qalam.css_audit import audit_css, audit_html_markup, fix_css, fix_html_markup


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

    def test_fix_css_preserves_comments_important_and_crlf(self) -> None:
        css = (
            ".card {\r\n"
            "    margin-left: 1rem;\r\n"
            "    border-top-right-radius: 4px;\r\n"
            "    text-align: right !important;\r\n"
            "    float: left;\r\n"
            "}\r\n"
            "/* margin-right: 2rem; */\r\n"
            "/* inline */ .row { padding-left: 8px; padding-right: 4px; }\r\n"
        )
        fixed, count = fix_css(css)
        self.assertEqual(count, 6)
        self.assertIn("margin-inline-start: 1rem;\r\n", fixed)
        self.assertIn("border-start-end-radius: 4px;\r\n", fixed)
        self.assertIn("text-align: end !important;\r\n", fixed)
        self.assertIn("float: inline-start;\r\n", fixed)
        self.assertIn("/* margin-right: 2rem; */\r\n", fixed)
        self.assertIn(
            "/* inline */ .row { padding-inline-start: 8px; padding-inline-end: 4px; }\r\n",
            fixed,
        )
        self.assertEqual(audit_css(fixed), [])

    def test_fix_css_noop_when_clean(self) -> None:
        css = ".card { margin-inline-start: 1rem; text-align: start; }\n"
        fixed, count = fix_css(css)
        self.assertEqual(count, 0)
        self.assertEqual(fixed, css)

    def test_fix_html_markup(self) -> None:
        fixed_missing, count_missing = fix_html_markup('<html lang="ar-MA"><body></body></html>')
        self.assertEqual(count_missing, 1)
        self.assertEqual(fixed_missing, '<html lang="ar-MA" dir="rtl"><body></body></html>')
        self.assertEqual(audit_html_markup(fixed_missing), [])

        fixed_wrong, count_wrong = fix_html_markup('<html lang="fa" dir="ltr"></html>')
        self.assertEqual(count_wrong, 1)
        self.assertEqual(fixed_wrong, '<html lang="fa" dir="rtl"></html>')
        self.assertEqual(audit_html_markup(fixed_wrong), [])

        ltr_html = '<html lang="en"><body></body></html>'
        self.assertEqual(fix_html_markup(ltr_html), (ltr_html, 0))

        no_lang = "<html><body></body></html>"
        self.assertEqual(fix_html_markup(no_lang), (no_lang, 0))


if __name__ == "__main__":
    unittest.main()
