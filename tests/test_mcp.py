"""Tests for the zero-dependency qalam MCP server adapter and `qalam mcp` CLI."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

from qalam.mcp import MCP_TOOLS, QalamMcpServer


def _call_tool(server: QalamMcpServer, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    response = server.handle_message(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments},
        }
    )
    assert response is not None
    assert "result" in response, response
    result = response["result"]
    assert isinstance(result, dict)
    return result


def _decode_tool_json(result: dict[str, Any]) -> dict[str, Any]:
    assert result["isError"] is False, result
    content = result["content"]
    assert isinstance(content, list) and len(content) == 1
    assert content[0]["type"] == "text"
    parsed = json.loads(content[0]["text"])
    assert isinstance(parsed, dict)
    return parsed


class TestMcpProtocol(unittest.TestCase):
    def test_handshake_ping_tools_list_and_jsonrpc_errors(self) -> None:
        server = QalamMcpServer(version="0.1.0")

        init_resp = server.handle_message(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {"protocolVersion": "2025-03-26", "clientInfo": {"name": "test"}},
            }
        )
        assert init_resp is not None
        self.assertEqual(init_resp["result"]["protocolVersion"], "2025-03-26")
        self.assertEqual(init_resp["result"]["serverInfo"], {"name": "qalam", "version": "0.1.0"})
        self.assertIn("tools", init_resp["result"]["capabilities"])

        self.assertIsNone(
            server.handle_message({"jsonrpc": "2.0", "method": "notifications/initialized"})
        )
        self.assertTrue(server.initialized)
        self.assertIsNone(
            server.handle_message({"jsonrpc": "2.0", "method": "notifications/other"})
        )

        ping_resp = server.handle_message({"jsonrpc": "2.0", "id": 2, "method": "ping"})
        assert ping_resp is not None
        self.assertEqual(ping_resp["result"], {})

        list_resp = server.handle_message({"jsonrpc": "2.0", "id": 3, "method": "tools/list"})
        assert list_resp is not None
        listed_names = [tool["name"] for tool in list_resp["result"]["tools"]]
        self.assertEqual(listed_names, [t.name for t in MCP_TOOLS])
        self.assertEqual(len(listed_names), 8)

        unknown_method = server.handle_message({"jsonrpc": "2.0", "id": 4, "method": "unknown/op"})
        assert unknown_method is not None
        self.assertEqual(unknown_method["error"]["code"], -32601)

        unknown_tool = server.handle_message(
            {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "nope"}}
        )
        assert unknown_tool is not None
        self.assertEqual(unknown_tool["error"]["code"], -32602)

        bad_request = server.handle_message({"jsonrpc": "1.0", "id": 6, "method": "ping"})
        assert bad_request is not None
        self.assertEqual(bad_request["error"]["code"], -32600)

    def test_stdio_ndjson_and_content_length_framing(self) -> None:
        server = QalamMcpServer(version="0.1.0")
        requests = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {"name": "qalam_convert_date", "arguments": {"date": "2024-09-11"}},
            },
        ]
        ndjson_in = io.BytesIO(
            b"\n".join(json.dumps(req).encode("utf-8") for req in requests) + b"\n{not-json}\n"
        )
        ndjson_out = io.BytesIO()
        self.assertEqual(server.serve_stdio(ndjson_in, ndjson_out), 0)

        lines = [json.loads(line) for line in ndjson_out.getvalue().splitlines() if line]
        self.assertEqual(len(lines), 3)
        self.assertEqual(lines[0]["id"], 1)
        self.assertEqual(lines[0]["result"]["protocolVersion"], "2024-11-05")
        date_payload = _decode_tool_json(lines[1]["result"])
        self.assertEqual(date_payload["ethiopian"]["date"], "2017-01-01")
        self.assertEqual(date_payload["hijri"]["date"], "1446-03-07")
        self.assertEqual(lines[2]["error"]["code"], -32700)

        # Also verify Content-Length framing
        req_bytes = json.dumps(
            {"jsonrpc": "2.0", "id": 9, "method": "ping"},
            ensure_ascii=False,
        ).encode("utf-8")
        framed_in = io.BytesIO(
            f"Content-Length: {len(req_bytes)}\r\n\r\n".encode("ascii") + req_bytes
        )
        framed_out = io.BytesIO()
        self.assertEqual(QalamMcpServer().serve_stdio(framed_in, framed_out), 0)
        raw_out = framed_out.getvalue()
        header, _, body = raw_out.partition(b"\r\n\r\n")
        self.assertIn(b"Content-Length:", header)
        self.assertEqual(json.loads(body.decode("utf-8"))["result"], {})


class TestMcpTools(unittest.TestCase):
    def test_text_bidi_script_and_date_tools(self) -> None:
        server = QalamMcpServer()

        norm = _decode_tool_json(
            _call_tool(
                server,
                "qalam_normalize",
                {"text": "مَرْحَبًا ٢٠٢٦", "strip_diacritics": True, "digits": "western"},
            )
        )
        self.assertEqual(norm["normalized"], "مرحبا 2026")
        self.assertEqual(norm["digit_styles_before"], ["eastern"])
        self.assertEqual(norm["digit_styles_after"], ["western"])

        bad_norm = _call_tool(server, "qalam_normalize", {"text": "abc", "digits": "roman"})
        self.assertTrue(bad_norm["isError"])

        bidi = _decode_tool_json(
            _call_tool(server, "qalam_bidi_check", {"text": "اتصل على +212-600-000000"})
        )
        self.assertFalse(bidi["is_safe"])
        self.assertTrue(bidi["contains_rtl"])
        self.assertEqual(bidi["findings"][0]["code"], "BIDI_UNISOLATED_LTR_TOKEN")

        iso = _decode_tool_json(
            _call_tool(
                server,
                "qalam_bidi_isolate",
                {"text": "اتصل على +212-600-000000", "use_fsi": True},
            )
        )
        self.assertTrue(iso["changed"])
        self.assertIn("\u2068+212-600-000000\u2069", iso["isolated"])

        clean_am = _decode_tool_json(
            _call_tool(server, "qalam_script_qa", {"text": "ሰላም፣ እንዴት ነህ።", "lang": "am"})
        )
        self.assertTrue(clean_am["is_clean"])

        broken_ti = _decode_tool_json(
            _call_tool(server, "qalam_script_qa", {"text": "\u135dሰላም", "lang": "am"})
        )
        self.assertFalse(broken_ti["is_clean"])
        self.assertGreaterEqual(broken_ti["finding_count"], 1)

        bad_date = _call_tool(server, "qalam_convert_date", {"date": "not-a-date"})
        self.assertTrue(bad_date["isError"])

    def test_audit_css_i18n_scan_and_root_containment(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            css = root / "app.css"
            css.write_text(".card { margin-left: 12px; text-align: left; }\n", encoding="utf-8")
            html = root / "index.html"
            html.write_text('<html lang="ar"><body></body></html>\n', encoding="utf-8")
            en_json = root / "en.json"
            en_json.write_text(json.dumps({"greet": "Hello {name}"}), encoding="utf-8")
            ar_json = root / "ar.json"
            ar_json.write_text(json.dumps({"greet": "مرحبا"}), encoding="utf-8")

            outside = root.parent / f"{root.name}_outside.txt"
            outside.write_text("secret", encoding="utf-8")
            try:
                server = QalamMcpServer(root_dir=root)

                # Inline CSS & HTML audit + fix preview
                inline_css = _decode_tool_json(
                    _call_tool(
                        server,
                        "qalam_audit_css",
                        {
                            "content": ".box { padding-right: 8px; }",
                            "filename": "box.css",
                            "fix": True,
                        },
                    )
                )
                self.assertEqual(inline_css["kind"], "css")
                self.assertEqual(inline_css["fix_count"], 1)
                self.assertEqual(inline_css["fixed_content"], ".box { padding-inline-end: 8px; }")
                self.assertTrue(inline_css["is_clean"])

                inline_html = _decode_tool_json(
                    _call_tool(
                        server,
                        "qalam_audit_css",
                        {"content": '<html lang="ar"></html>', "fix": True},
                    )
                )
                self.assertEqual(inline_html["kind"], "html")
                self.assertIn('dir="rtl"', inline_html["fixed_content"])

                # Inline JSON & PO i18n audits
                inline_i18n = _decode_tool_json(
                    _call_tool(
                        server,
                        "qalam_audit_i18n",
                        {
                            "source_messages": {
                                "items": {"one": "{count} item", "other": "{count} items"}
                            },
                            "target_messages": {
                                "items": {"one": "{count} عنصر", "other": "{count} عناصر"}
                            },
                            "target_lang": "ar",
                        },
                    )
                )
                self.assertFalse(inline_i18n["is_clean"])
                self.assertTrue(
                    any(
                        f["code"] == "I18N_INCOMPLETE_ARABIC_PLURALS"
                        for f in inline_i18n["findings"]
                    )
                )

                inline_po = _decode_tool_json(
                    _call_tool(
                        server,
                        "qalam_audit_i18n",
                        {
                            "target_text": (
                                'msgid ""\nmsgstr ""\n"Language: ar\\n"\n\n'
                                'msgid "Hello {name}"\nmsgstr "مرحبا"\n'
                            ),
                            "format": "po",
                        },
                    )
                )
                self.assertFalse(inline_po["is_clean"])
                self.assertEqual(inline_po["findings"][0]["code"], "I18N_PLACEHOLDER_MISMATCH")

                # File-based i18n audit inside root_dir
                file_i18n = _decode_tool_json(
                    _call_tool(
                        server,
                        "qalam_audit_i18n",
                        {"source_path": "en.json", "target_path": "ar.json", "target_lang": "ar"},
                    )
                )
                self.assertFalse(file_i18n["is_clean"])
                self.assertEqual(file_i18n["findings"][0]["code"], "I18N_PLACEHOLDER_MISMATCH")

                # Scan with ignore pattern skips matching paths
                scan_ignored = _decode_tool_json(
                    _call_tool(
                        server,
                        "qalam_scan_project",
                        {"paths": ["."], "ignore": ["*.css", "*.html"]},
                    )
                )
                self.assertEqual(scan_ignored["total_findings"], 0)

                # Scan without fix, then scan with fix
                scan_before = _decode_tool_json(
                    _call_tool(server, "qalam_scan_project", {"paths": ["."]})
                )
                self.assertEqual(scan_before["total_findings"], 3)

                scan_fixed = _decode_tool_json(
                    _call_tool(server, "qalam_scan_project", {"paths": ["."], "fix": True})
                )
                self.assertEqual(scan_fixed["total_fixes"], 3)
                self.assertEqual(scan_fixed["total_findings"], 0)

                # Workspace containment blocks traversal outside root_dir
                escaped = _call_tool(
                    server,
                    "qalam_scan_project",
                    {"paths": [f"../{outside.name}"]},
                )
                self.assertTrue(escaped["isError"])
                self.assertIn("escapes", escaped["content"][0]["text"])

                escaped_abs = _call_tool(
                    server,
                    "qalam_audit_css",
                    {"path": str(outside)},
                )
                self.assertTrue(escaped_abs["isError"])
                self.assertIn("escapes", escaped_abs["content"][0]["text"])
            finally:
                outside.unlink(missing_ok=True)

    def test_cli_mcp_subprocess_and_invalid_root(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "clean.css").write_text(".x { margin-inline-start: 4px; }\n", encoding="utf-8")

            env = dict(os.environ)
            src_dir = str(Path(__file__).resolve().parent.parent / "src")
            env["PYTHONPATH"] = (
                f"{src_dir}{os.pathsep}{env['PYTHONPATH']}" if "PYTHONPATH" in env else src_dir
            )

            payload = (
                json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
                + "\n"
                + json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"})
                + "\n"
                + json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": 2,
                        "method": "tools/call",
                        "params": {"name": "qalam_scan_project", "arguments": {"paths": ["."]}},
                    }
                )
                + "\n"
            )
            proc = subprocess.run(
                [sys.executable, "-m", "qalam", "mcp", "--root", str(root)],
                input=payload,
                text=True,
                capture_output=True,
                env=env,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            responses = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
            self.assertEqual(len(responses), 2)
            self.assertEqual(responses[0]["result"]["serverInfo"]["name"], "qalam")
            scan_out = _decode_tool_json(responses[1]["result"])
            self.assertEqual(scan_out["total_findings"], 0)

            bad_root = subprocess.run(
                [sys.executable, "-m", "qalam", "mcp", "--root", str(root / "missing")],
                text=True,
                capture_output=True,
                env=env,
                check=False,
            )
            self.assertEqual(bad_root.returncode, 2)
            self.assertIn("Error:", bad_root.stderr)


if __name__ == "__main__":
    unittest.main()
