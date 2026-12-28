"""Integration tests covering real-world NGO/civic JSON, PO, HTML, and CSS repositories."""

from __future__ import annotations

import io
import json
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from qalam.cli import main

_FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"
_CLEAN_PORTAL = _FIXTURES_DIR / "civic_health_portal"
_BROKEN_PORTAL = _FIXTURES_DIR / "ngo_aid_broken"


def _run_cli(args: list[str]) -> tuple[int, str, str]:
    stdout = io.StringIO()
    stderr = io.StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
        code = main(args)
    return code, stdout.getvalue(), stderr.getvalue()


class TestNgoCivicIntegration(unittest.TestCase):
    def test_clean_civic_health_portal_passes_all_checks(self) -> None:
        code_scan, out_scan, err_scan = _run_cli(["scan", "--json", str(_CLEAN_PORTAL)])
        self.assertEqual(code_scan, 0, err_scan)
        scan_payload = json.loads(out_scan)
        self.assertEqual(scan_payload["total_findings"], 0)

        code_css, out_css, _ = _run_cli(["audit-css", "--json", str(_CLEAN_PORTAL)])
        self.assertEqual(code_css, 0)
        self.assertEqual(json.loads(out_css), [])

        en_json = _CLEAN_PORTAL / "locales" / "en.json"
        for lang, filename in (("ar", "ar.json"), ("am", "am.json"), ("zgh", "zgh.json")):
            code_i18n, out_i18n, err_i18n = _run_cli(
                [
                    "audit-i18n",
                    "--source",
                    str(en_json),
                    "--target",
                    str(_CLEAN_PORTAL / "locales" / filename),
                    "--lang",
                    lang,
                    "--json",
                ]
            )
            self.assertEqual(code_i18n, 0, f"{filename}: {out_i18n} {err_i18n}")
            self.assertEqual(json.loads(out_i18n), [])

        pot_file = _CLEAN_PORTAL / "locales" / "messages.pot"
        for po_name in ("ar.po", "sw.po"):
            po_path = _CLEAN_PORTAL / "locales" / po_name
            code_po, out_po, err_po = _run_cli(
                ["audit-i18n", "--source", str(pot_file), "--target", str(po_path), "--json"]
            )
            self.assertEqual(code_po, 0, f"{po_name}: {out_po} {err_po}")
            self.assertEqual(json.loads(out_po), [])

            # Standalone PO audit infers language from PO Language header
            code_standalone, out_standalone, _ = _run_cli(
                ["audit-i18n", "--target", str(po_path), "--json"]
            )
            self.assertEqual(code_standalone, 0)
            self.assertEqual(json.loads(out_standalone), [])

    def test_broken_ngo_json_and_po_bundles_report_expected_findings(self) -> None:
        en_json = _BROKEN_PORTAL / "locales" / "en.json"

        code_ar, out_ar, _ = _run_cli(
            [
                "audit-i18n",
                "--source",
                str(en_json),
                "--target",
                str(_BROKEN_PORTAL / "locales" / "ar.json"),
                "--lang",
                "ar",
                "--json",
            ]
        )
        self.assertEqual(code_ar, 1)
        ar_codes = {item["code"] for item in json.loads(out_ar)}
        self.assertEqual(
            ar_codes,
            {
                "I18N_MISSING_KEY",
                "I18N_PLACEHOLDER_MISMATCH",
                "I18N_MIXED_DIGITS",
                "I18N_INCOMPLETE_ARABIC_PLURALS",
            },
        )

        code_fr, out_fr, _ = _run_cli(
            [
                "audit-i18n",
                "--source",
                str(en_json),
                "--target",
                str(_BROKEN_PORTAL / "locales" / "fr.json"),
                "--lang",
                "fr",
                "--json",
            ]
        )
        self.assertEqual(code_fr, 1)
        fr_codes = {item["code"] for item in json.loads(out_fr)}
        self.assertEqual(fr_codes, {"I18N_EMPTY_VALUE", "I18N_INCOMPLETE_PLURALS"})

        code_am, out_am, _ = _run_cli(
            [
                "audit-i18n",
                "--source",
                str(en_json),
                "--target",
                str(_BROKEN_PORTAL / "locales" / "am.json"),
                "--lang",
                "am",
                "--json",
            ]
        )
        self.assertEqual(code_am, 1)
        am_codes = {item["code"] for item in json.loads(out_am)}
        self.assertIn("ETHIOPIC_PUNCTUATION_SPACING", am_codes)
        self.assertIn("ETHIOPIC_MIXED_PUNCTUATION", am_codes)

        code_zgh, out_zgh, _ = _run_cli(
            [
                "audit-i18n",
                "--source",
                str(en_json),
                "--target",
                str(_BROKEN_PORTAL / "locales" / "zgh.json"),
                "--lang",
                "zgh",
                "--json",
            ]
        )
        self.assertEqual(code_zgh, 1)
        zgh_codes = {item["code"] for item in json.loads(out_zgh)}
        self.assertIn("TIFINAGH_DANGLING_LABIALIZATION", zgh_codes)

        code_po, out_po, _ = _run_cli(
            [
                "audit-i18n",
                "--source",
                str(_BROKEN_PORTAL / "locales" / "en.pot"),
                "--target",
                str(_BROKEN_PORTAL / "locales" / "ar.po"),
                "--json",
            ]
        )
        self.assertEqual(code_po, 1)
        po_codes = {item["code"] for item in json.loads(out_po)}
        self.assertEqual(
            po_codes,
            {
                "I18N_FUZZY_TRANSLATION",
                "I18N_PLACEHOLDER_MISMATCH",
                "I18N_INCOMPLETE_ARABIC_PLURALS",
                "I18N_MISSING_KEY",
            },
        )

    def test_broken_ngo_css_html_and_bidi_override_repo_scan_and_fix(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "ngo_aid_broken"
            shutil.copytree(_BROKEN_PORTAL, repo)

            css_src = repo / "styles" / "legacy.css.fixture"
            css_target = repo / "styles" / "legacy.css"
            css_src.rename(css_target)

            html_src = repo / "templates" / "portal.html.fixture"
            html_target = repo / "templates" / "portal.html"
            html_src.rename(html_target)

            # Inject a Trojan Source BiDi override inside a PO file to verify `scan` checks .po
            po_file = repo / "locales" / "ar.po"
            po_file.write_text(
                po_file.read_text(encoding="utf-8") + '\nmsgid "Test"\nmsgstr "نص \u202eخطر"\n',
                encoding="utf-8",
            )

            code_before, out_before, _ = _run_cli(["scan", "--json", str(repo)])
            self.assertEqual(code_before, 1)
            before_payload = json.loads(out_before)
            self.assertEqual(len(before_payload["markup_findings"]), 8)
            self.assertGreaterEqual(len(before_payload["bidi_findings"]), 1)
            self.assertEqual(before_payload["bidi_findings"][0]["code"], "BIDI_OVERRIDE")

            # Remove the BiDi override, then verify `scan --fix` resolves all CSS & HTML findings
            po_file.write_text(
                (_BROKEN_PORTAL / "locales" / "ar.po").read_text(encoding="utf-8"),
                encoding="utf-8",
            )

            code_fix, out_fix, err_fix = _run_cli(["scan", "--fix", "--json", str(repo)])
            self.assertEqual(code_fix, 0, err_fix)
            fix_payload = json.loads(out_fix)
            self.assertEqual(fix_payload["total_fixes"], 8)
            self.assertEqual(fix_payload["total_findings"], 0)
            self.assertIn('dir="rtl"', html_target.read_text(encoding="utf-8"))
            fixed_css = css_target.read_text(encoding="utf-8")
            self.assertIn("margin-inline-start: 16px;", fixed_css)
            self.assertIn("inset-inline-end: 8px !important;", fixed_css)
            self.assertIn("float: inline-end;", fixed_css)


if __name__ == "__main__":
    unittest.main()
