"""Scale and hot-path parity tests for large localization bundles and scans."""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from qalam import (
    audit_locale_pair,
    audit_po_catalog,
    audit_script_qa,
    check_bidi_safety,
    detect_digit_styles,
    parse_po,
    profile_scripts,
)
from qalam.bidi import check_bidi_controls, has_rtl_characters
from qalam.cli import main as cli_main
from qalam.normalize import update_digit_styles


class TestScaleAndHotPaths(unittest.TestCase):
    def test_large_json_bundle_10k_plus_keys_clean_and_tail_errors(self) -> None:
        source: dict[str, dict[str, str]] = {}
        target_ar: dict[str, dict[str, str]] = {}
        target_am: dict[str, dict[str, str]] = {}

        for group in range(10):
            src_group: dict[str, str] = {}
            ar_group: dict[str, str] = {}
            am_group: dict[str, str] = {}
            for idx in range(1050):
                key = f"k_{idx}"
                src_group[key] = f"Record {idx} for {{user}}"
                ar_group[key] = f"سجل {idx} للمستخدم {{user}}"
                am_group[key] = f"መዝገብ {idx} ለ {{user}}"
            source[f"g_{group}"] = src_group
            target_ar[f"g_{group}"] = ar_group
            target_am[f"g_{group}"] = am_group

        self.assertEqual(audit_locale_pair(source, target_ar, target_lang="ar"), [])
        self.assertEqual(audit_locale_pair(source, target_am, target_lang="am"), [])

        # Inject errors near the end of the 10,500-key bundle to verify full coverage
        target_ar["g_9"]["k_1049"] = "سجل بدون متغير \u202e"
        del target_ar["g_9"]["k_1048"]
        findings = audit_locale_pair(source, target_ar, target_lang="ar")
        codes = {f.code for f in findings}
        self.assertIn("I18N_MISSING_KEY", codes)
        self.assertIn("I18N_PLACEHOLDER_MISMATCH", codes)
        self.assertIn("BIDI_OVERRIDE", codes)

    def test_large_po_catalog_10k_entries(self) -> None:
        pot_lines = [
            'msgid ""',
            'msgstr ""',
            '"Content-Type: text/plain; charset=UTF-8\\n"',
            "",
        ]
        po_lines = [
            'msgid ""',
            'msgstr ""',
            '"Language: fr\\n"',
            '"Plural-Forms: nplurals=3; plural=(n==0 || n==1 ? 0 : n%1000000==0 ? 1 : 2);\\n"',
            "",
        ]
        for idx in range(10_000):
            pot_lines.extend([f'msgid "Alert {idx}: {{user}}"', 'msgstr ""', ""])
            po_lines.extend(
                [
                    f'msgid "Alert {idx}: {{user}}"',
                    f'msgstr "Alerte {idx} : {{user}}"',
                    "",
                ]
            )

        pot_cat = parse_po("\n".join(pot_lines))
        po_cat = parse_po("\n".join(po_lines))
        self.assertEqual(len(po_cat.entries), 10_000)
        self.assertEqual(audit_po_catalog(po_cat, source=pot_cat), [])

    def test_single_pass_scan_catches_markup_and_bidi_and_fixes_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for idx in range(30):
                (root / f"clean_{idx}.css").write_text(
                    ".card { margin-inline-start: 4px; }\n",
                    encoding="utf-8",
                )
                (root / f"clean_{idx}.json").write_text(
                    json.dumps({"greeting": f"مرحبا {idx}"}, ensure_ascii=False),
                    encoding="utf-8",
                )

            broken_css = root / "legacy.css"
            broken_css.write_text(".btn { margin-left: 12px; }\n", encoding="utf-8")
            broken_po = root / "notes.po"
            broken_po.write_text(
                'msgid "hi"\nmsgstr "مرحبا \u202e"\n',
                encoding="utf-8",
            )

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = cli_main(["scan", "--json", str(root)])
            self.assertEqual(rc, 1)
            payload = json.loads(buf.getvalue())
            self.assertEqual(len(payload["markup_findings"]), 1)
            self.assertEqual(len(payload["bidi_findings"]), 2)  # BIDI_OVERRIDE + UNCLOSED_EMBEDDING

            with contextlib.redirect_stdout(io.StringIO()):
                fix_rc = cli_main(["scan", "--fix", "--json", str(root)])
            self.assertEqual(fix_rc, 1)  # PO BiDi override remains
            self.assertIn("margin-inline-start: 12px;", broken_css.read_text(encoding="utf-8"))

    def test_hot_path_edge_case_parity(self) -> None:
        # Long non-ASCII string with RTL character only at the end
        self.assertFalse(has_rtl_characters("é" * 80))
        self.assertTrue(has_rtl_characters("é" * 80 + "ش"))
        self.assertTrue(has_rtl_characters("é" * 80 + "\u200f"))
        self.assertFalse(has_rtl_characters("plain ascii " * 10))

        # Script profiling on repeated text
        scripts = profile_scripts("مرحبا " * 200 + "Hello " * 50)
        self.assertEqual(scripts, {"Arabic": 1000, "Latin": 250})

        # Direct control scan matches check_bidi_safety findings
        sample = "abc \u202e def \u2066 ghi"
        self.assertEqual(
            check_bidi_controls(sample),
            check_bidi_safety(sample, check_unisolated_tokens=False).findings,
        )

        # Digit style tracking short-circuits accurately
        styles: set[str] = set()
        update_digit_styles("no digits here", styles)
        self.assertEqual(styles, set())
        update_digit_styles("123", styles)
        update_digit_styles("٤٥٦", styles)
        update_digit_styles("۷۸۹", styles)
        self.assertEqual(styles, {"western", "eastern", "extended"})
        self.assertEqual(detect_digit_styles("١٢٣ 45"), {"western", "eastern"})

        # ASCII-only input with Amharic/Amazigh language tags still flags expected script
        am_findings = audit_script_qa("Save patient record", lang="am")
        self.assertEqual([f.code for f in am_findings], ["EXPECTED_ETHIOPIC_SCRIPT"])
        zgh_findings = audit_script_qa("Save patient record", lang="zgh")
        self.assertEqual([f.code for f in zgh_findings], ["EXPECTED_TIFINAGH_SCRIPT"])
