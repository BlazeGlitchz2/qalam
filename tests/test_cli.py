"""Integration tests for the qalam CLI."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from qalam.cli import main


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


if __name__ == "__main__":
    unittest.main()
