"""Integration tests for the qalam CLI."""

from __future__ import annotations

import io
import json
import os
import stat
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from qalam.cli import atomic_write_text, main


def _run_cli(args: list[str]) -> tuple[int, str, str]:
    stdout = io.StringIO()
    stderr = io.StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
        code = main(args)
    return code, stdout.getvalue(), stderr.getvalue()


class TestCli(unittest.TestCase):
    def test_normalize_command(self) -> None:
        code, out, _ = _run_cli(
            ["normalize", "--strip-diacritics", "--digits", "western", "مَرْحَبًا ٢٠٢٦"]
        )
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), "مرحبا 2026")

    def test_bidi_check_and_isolate_commands(self) -> None:
        code, out, _ = _run_cli(["bidi-check", "--json", "اتصل على +212-600-000000"])
        self.assertEqual(code, 1)
        payload = json.loads(out)
        self.assertFalse(payload["is_safe"])

        code_iso, isolated, _ = _run_cli(["bidi-isolate", "اتصل على +212-600-000000"])
        self.assertEqual(code_iso, 0)
        code_ok, _, _ = _run_cli(["bidi-check", isolated.strip()])
        self.assertEqual(code_ok, 0)

    def test_date_command_json(self) -> None:
        code, out, _ = _run_cli(["date", "--json", "--from", "gregorian", "2024-09-11"])
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(data["ethiopian"]["date"], "2017-01-01")
        self.assertEqual(data["hijri"]["date"], "1446-03-07")

    def test_date_command_invalid_returns_2(self) -> None:
        code, _, err = _run_cli(["date", "not-a-date"])
        self.assertEqual(code, 2)
        self.assertIn("Error", err)

    def test_audit_css_and_i18n_and_scan(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            css = root / "style.css"
            html = root / "index.html"
            en = root / "en.json"
            ar = root / "ar.json"

            css.write_text(".box { margin-left: 10px; }", encoding="utf-8")
            html.write_text('<html lang="ar"><body></body></html>', encoding="utf-8")
            en.write_text(json.dumps({"hello": "Hello {name}"}), encoding="utf-8")
            ar.write_text(json.dumps({"hello": "مرحبا {name}"}), encoding="utf-8")

            code_css, out_css, _ = _run_cli(["audit-css", "--json", str(root)])
            self.assertEqual(code_css, 1)
            self.assertEqual(len(json.loads(out_css)), 2)

            code_i18n, out_i18n, _ = _run_cli(
                ["audit-i18n", "--source", str(en), "--target", str(ar), "--json"]
            )
            self.assertEqual(code_i18n, 0)
            self.assertEqual(json.loads(out_i18n), [])

            code_scan, out_scan, _ = _run_cli(["scan", "--json", str(css), str(html)])
            self.assertEqual(code_scan, 1)
            scan_payload = json.loads(out_scan)
            self.assertEqual(scan_payload["total_findings"], 2)
            self.assertEqual(len(scan_payload["paths"]), 2)

    def test_audit_css_fix_atomic_and_preserves_mode(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            css = root / "style.css"
            html = root / "index.html"
            css.write_bytes(b".box { margin-left: 10px;\r\n text-align: left !important; }\r\n")
            os.chmod(css, 0o640)
            html.write_text('<html lang="ar"><body></body></html>', encoding="utf-8")

            code_fix, out_fix, err_fix = _run_cli(["audit-css", "--fix", "--json", str(root)])
            self.assertEqual(code_fix, 0, err_fix)
            payload = json.loads(out_fix)
            self.assertEqual(payload["total_fixes"], 3)
            self.assertEqual(payload["remaining_findings"], [])
            self.assertEqual(stat.S_IMODE(css.stat().st_mode), 0o640)
            self.assertEqual(
                css.read_bytes(),
                b".box { margin-inline-start: 10px;\r\n text-align: start !important; }\r\n",
            )
            self.assertEqual(
                html.read_text(encoding="utf-8"),
                '<html lang="ar" dir="rtl"><body></body></html>',
            )

    def test_audit_css_fix_reports_unfixable_html_missing_lang(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            css = root / "style.css"
            html = root / "index.html"
            css.write_text(".box { padding-right: 4px; }\n", encoding="utf-8")
            html.write_text("<html><body></body></html>", encoding="utf-8")

            code, out, _ = _run_cli(["audit-css", "--fix", str(root)])
            self.assertEqual(code, 1)
            self.assertIn("Fixed 1 issue(s) across 1 file(s).", out)
            self.assertIn("HTML_MISSING_LANG", out)

    def test_scan_fix_updates_markup_and_leaves_clean(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            css = root / "app.css"
            css.write_text(".btn { float: right; }\n", encoding="utf-8")

            code, out, _ = _run_cli(["scan", "--fix", "--json", str(root)])
            self.assertEqual(code, 0)
            payload = json.loads(out)
            self.assertEqual(payload["total_fixes"], 1)
            self.assertEqual(payload["total_findings"], 0)
            self.assertEqual(css.read_text(encoding="utf-8"), ".btn { float: inline-end; }\n")

    def test_atomic_write_text_cleans_temp_on_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "sample.css"
            target.write_text("original", encoding="utf-8")
            with (
                patch("qalam.scanner.os.replace", side_effect=OSError("disk full")),
                self.assertRaises(OSError),
            ):
                atomic_write_text(target, "updated")
            self.assertEqual(target.read_text(encoding="utf-8"), "original")
            self.assertEqual(list(Path(tmp).iterdir()), [target])

    def test_hardened_error_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bad_utf8 = root / "broken.css"
            bad_utf8.write_bytes(b"\xff\xfe\xfd")
            bad_json = root / "bad.json"
            bad_json.write_text("{bad", encoding="utf-8")
            list_json = root / "list.json"
            list_json.write_text("[]", encoding="utf-8")
            good_json = root / "en.json"
            good_json.write_text('{"a": "1"}', encoding="utf-8")
            bad_txt = root / "binary.txt"
            bad_txt.write_bytes(b"\xff\xfe")

            code, _, err = _run_cli(["audit-css", str(root / "missing")])
            self.assertEqual(code, 2)
            self.assertIn("Error: path not found", err)

            code, _, err = _run_cli(["audit-css", str(bad_utf8)])
            self.assertEqual(code, 2)
            self.assertIn("Error:", err)

            code, _, err = _run_cli(
                ["audit-i18n", "--source", str(root), "--target", str(good_json)]
            )
            self.assertEqual(code, 2)
            self.assertIn("expected a file", err)

            code, _, err = _run_cli(
                ["audit-i18n", "--source", str(good_json), "--target", str(bad_json)]
            )
            self.assertEqual(code, 2)
            self.assertIn("invalid JSON", err)

            code, _, err = _run_cli(
                ["audit-i18n", "--source", str(good_json), "--target", str(list_json)]
            )
            self.assertEqual(code, 2)
            self.assertIn("top-level JSON object", err)

            code, _, err = _run_cli(["scan", str(root / "nope")])
            self.assertEqual(code, 2)
            self.assertIn("Error: path not found", err)

            # scan skips non-UTF-8 .txt files gracefully
            code, _, _ = _run_cli(["scan", str(bad_txt)])
            self.assertEqual(code, 0)

    def test_script_qa_command(self) -> None:
        code_ok, out_ok, _ = _run_cli(["script-qa", "--lang", "am", "ሰላም፣ እንዴት ነህ።"])
        self.assertEqual(code_ok, 0)
        self.assertIn("OK:", out_ok)

        code_bad, out_bad, _ = _run_cli(["script-qa", "--json", "--lang", "zgh", "\u2d6fⴰⵎⴰⵣⵉⵖ"])
        self.assertEqual(code_bad, 1)
        payload = json.loads(out_bad)
        self.assertEqual(payload[0]["code"], "TIFINAGH_DANGLING_LABIALIZATION")

    def test_audit_i18n_french_and_swahili_plurals(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            en = root / "en.json"
            fr = root / "fr.json"
            en.write_text(json.dumps({"hello": "Hello"}), encoding="utf-8")
            fr.write_text(
                json.dumps(
                    {
                        "hello": "Bonjour",
                        "files": {"one": "{n} fichier", "other": "{n} fichiers"},
                    }
                ),
                encoding="utf-8",
            )
            code, out, _ = _run_cli(
                ["audit-i18n", "--source", str(en), "--target", str(fr), "--lang", "fr", "--json"]
            )
            self.assertEqual(code, 1)
            findings = json.loads(out)
            self.assertEqual(findings[0]["code"], "I18N_INCOMPLETE_PLURALS")

    def test_audit_i18n_po_and_format_error_handling(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            en_json = root / "en.json"
            en_json.write_text('{"hi": "Hi"}', encoding="utf-8")
            ar_po = root / "ar.po"
            ar_po.write_text(
                'msgid ""\nmsgstr ""\n"Language: ar\\n"\n\nmsgid "Hi"\nmsgstr "مرحبا"\n',
                encoding="utf-8",
            )
            bad_po = root / "bad.po"
            bad_po.write_text('msgstr "orphan"\n', encoding="utf-8")

            code_ok, out_ok, _ = _run_cli(["audit-i18n", "--target", str(ar_po), "--json"])
            self.assertEqual(code_ok, 0)
            self.assertEqual(json.loads(out_ok), [])

            # Missing --source for JSON returns exit code 2
            code_missing_src, _, err_missing_src = _run_cli(
                ["audit-i18n", "--target", str(en_json)]
            )
            self.assertEqual(code_missing_src, 2)
            self.assertIn("--source is required", err_missing_src)

            # Mixing JSON and PO formats returns exit code 2
            code_mix, _, err_mix = _run_cli(
                ["audit-i18n", "--source", str(en_json), "--target", str(ar_po)]
            )
            self.assertEqual(code_mix, 2)
            self.assertIn("same format", err_mix)

            # Malformed PO returns exit code 2
            code_bad_po, _, err_bad_po = _run_cli(["audit-i18n", "--target", str(bad_po)])
            self.assertEqual(code_bad_po, 2)
            self.assertIn("invalid PO file", err_bad_po)

    def test_version_flag(self) -> None:
        stdout = io.StringIO()
        with redirect_stdout(stdout), self.assertRaises(SystemExit) as ctx:
            main(["--version"])
        self.assertEqual(ctx.exception.code, 0)
        self.assertIn("qalam 0.1.0", stdout.getvalue())

    def test_config_file_ignore_fail_on_and_cli_overrides(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".git").mkdir()
            (root / "clean.css").write_text(
                ".box { margin-inline-start: 4px; }\n",
                encoding="utf-8",
            )
            (root / "ignored_dir").mkdir()
            (root / "ignored_dir" / "bad.css").write_text(
                ".box { margin-left: 4px; }\n",
                encoding="utf-8",
            )
            (root / "warn.html").write_text(
                "<!doctype html><html><body>hi</body></html>\n",
                encoding="utf-8",
            )
            cfg_path = root / ".qalam.json"
            cfg_path.write_text(
                json.dumps(
                    {
                        "ignore": ["ignored_dir"],
                        "scan_paths": ["."],
                        "digits": "western",
                        "fail_on": "error",
                        "fsi": True,
                        "default_lang": "fr",
                    }
                ),
                encoding="utf-8",
            )

            prev_cwd = Path.cwd()
            try:
                os.chdir(root)

                # Auto-discovered .qalam.json: ignored_dir skipped, warn.html warning allowed
                code_scan, out_scan, _ = _run_cli(["scan", "--json"])
                self.assertEqual(code_scan, 0)
                payload_scan = json.loads(out_scan)
                self.assertEqual(payload_scan["total_findings"], 1)
                self.assertEqual(payload_scan["markup_findings"][0]["severity"], "warning")

                # CLI --fail-on any overrides config fail_on='error'
                code_any, _, _ = _run_cli(["scan", "--fail-on", "any"])
                self.assertEqual(code_any, 1)

                # --no-config disables .qalam.json, so ignored_dir error is scanned and fails
                code_nocfg, out_nocfg, _ = _run_cli(["scan", "--no-config", "--json", "."])
                self.assertEqual(code_nocfg, 1)
                self.assertEqual(json.loads(out_nocfg)["total_findings"], 2)

                # --ignore works on audit-css and combines with config ignore
                code_css, out_css, _ = _run_cli(
                    ["audit-css", "--ignore", "warn.html", "--json", "."]
                )
                self.assertEqual(code_css, 0)
                self.assertEqual(json.loads(out_css), [])

                # Config defaults apply to normalize (digits) and bidi-isolate (fsi)
                code_norm, out_norm, _ = _run_cli(["normalize", "١٢٣"])
                self.assertEqual(code_norm, 0)
                self.assertEqual(out_norm.strip(), "123")

                code_norm_ovr, out_norm_ovr, _ = _run_cli(["normalize", "--digits", "keep", "١٢٣"])
                self.assertEqual(code_norm_ovr, 0)
                self.assertEqual(out_norm_ovr.strip(), "١٢٣")

                code_iso, out_iso, _ = _run_cli(["bidi-isolate", "اتصل +212-600"])
                self.assertEqual(code_iso, 0)
                self.assertIn("\u2068", out_iso)

                # --fail-on error also works on bidi-check and script-qa
                code_bidi_warn, _, _ = _run_cli(
                    ["bidi-check", "--fail-on", "error", "اتصل على +212-600-000000"]
                )
                self.assertEqual(code_bidi_warn, 0)

                code_bidi_err, _, _ = _run_cli(
                    ["bidi-check", "--fail-on", "error", "safe \u202e evil"]
                )
                self.assertEqual(code_bidi_err, 1)
            finally:
                os.chdir(prev_cwd)

            # Explicit --config works both before and after subcommand; missing returns exit 2
            code_pre, _, _ = _run_cli(["--config", str(cfg_path), "scan", str(root)])
            self.assertEqual(code_pre, 0)
            code_post, _, _ = _run_cli(["scan", "--config", str(cfg_path), str(root)])
            self.assertEqual(code_post, 0)

            code_missing, _, err_missing = _run_cli(
                ["scan", "--config", str(root / "nope.json"), str(root)]
            )
            self.assertEqual(code_missing, 2)
            self.assertIn("config file not found", err_missing)


if __name__ == "__main__":
    unittest.main()
