"""Tests for project configuration discovery, validation, and ignore filtering."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

from qalam import ConfigError, QalamConfig, discover_config_path, load_config
from qalam.config import merge_ignore_patterns, resolve_config
from qalam.scanner import CSS_EXTENSIONS, iter_files, scan_project_paths


class TestConfig(unittest.TestCase):
    def test_load_valid_config_and_discover_with_git_boundary(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / ".git").mkdir()
            nested = root / "packages" / "web"
            nested.mkdir(parents=True)

            cfg_path = root / ".qalam.json"
            cfg_path.write_text(
                json.dumps(
                    {
                        "ignore": ["fixtures", "*.min.css", "vendor/legacy"],
                        "scan_paths": ["src"],
                        "default_lang": "fr",
                        "digits": "western",
                        "fail_on": "error",
                        "fsi": True,
                        "no_token_check": True,
                    }
                ),
                encoding="utf-8",
            )

            discovered = discover_config_path(nested)
            self.assertEqual(discovered, cfg_path)

            cfg = load_config(cfg_path)
            self.assertEqual(cfg.ignore, ("fixtures", "*.min.css", "vendor/legacy"))
            self.assertEqual(cfg.scan_paths, ("src",))
            self.assertEqual(cfg.default_lang, "fr")
            self.assertEqual(cfg.digits, "western")
            self.assertEqual(cfg.fail_on, "error")
            self.assertTrue(cfg.fsi)
            self.assertTrue(cfg.no_token_check)
            self.assertEqual(cfg.source_path, cfg_path)

            # Stop discovery at nested .git boundary without escaping upward
            isolated = root / "isolated_subrepo"
            (isolated / ".git").mkdir(parents=True)
            self.assertIsNone(discover_config_path(isolated))

    def test_config_validation_errors(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            missing = root / "missing.json"
            with self.assertRaises(ConfigError):
                load_config(missing)

            with self.assertRaises(ConfigError):
                load_config(root)

            bad_json = root / "bad.json"
            bad_json.write_text("{not json", encoding="utf-8")
            with self.assertRaises(ConfigError):
                load_config(bad_json)

            not_obj = root / "list.json"
            not_obj.write_text('["a"]', encoding="utf-8")
            with self.assertRaises(ConfigError):
                load_config(not_obj)

            unknown_key = root / "unknown.json"
            unknown_key.write_text('{"ignores": ["dist"]}', encoding="utf-8")
            with self.assertRaises(ConfigError) as ctx_unknown:
                load_config(unknown_key)
            self.assertIn("unknown config key", str(ctx_unknown.exception))

            bad_digits = root / "digits.json"
            bad_digits.write_text('{"digits": "roman"}', encoding="utf-8")
            with self.assertRaises(ConfigError):
                load_config(bad_digits)

            bad_fail_on = root / "fail_on.json"
            bad_fail_on.write_text('{"fail_on": "warning"}', encoding="utf-8")
            with self.assertRaises(ConfigError):
                load_config(bad_fail_on)

            bad_ignore = root / "ignore.json"
            bad_ignore.write_text('{"ignore": "fixtures"}', encoding="utf-8")
            with self.assertRaises(ConfigError):
                load_config(bad_ignore)

            bad_bool = root / "fsi.json"
            bad_bool.write_text('{"fsi": "yes"}', encoding="utf-8")
            with self.assertRaises(ConfigError):
                load_config(bad_bool)

            with self.assertRaises(ConfigError):
                resolve_config(config_path=unknown_key, no_config=True)

            self.assertEqual(resolve_config(no_config=True, start=root), QalamConfig())

    def test_merge_ignore_patterns_and_scanner_exclusions(self) -> None:
        cfg = QalamConfig(ignore=("fixtures", "*.min.css"))
        merged = merge_ignore_patterns(cfg, ["*.min.css", "vendor/legacy", " "])
        self.assertEqual(merged, ("fixtures", "*.min.css", "vendor/legacy"))

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "src").mkdir()
            (root / "src" / "app.css").write_text(
                ".card { margin-inline-start: 1rem; }\n",
                encoding="utf-8",
            )
            (root / "src" / "bundle.min.css").write_text(
                ".card { margin-left: 1rem; }\n",
                encoding="utf-8",
            )
            (root / "fixtures").mkdir()
            (root / "fixtures" / "broken.css").write_text(
                ".bad { padding-left: 8px; }\n",
                encoding="utf-8",
            )
            (root / "vendor" / "legacy").mkdir(parents=True)
            (root / "vendor" / "legacy" / "old.css").write_text(
                ".old { text-align: left; }\n",
                encoding="utf-8",
            )

            prev_cwd = Path.cwd()
            try:
                os.chdir(root)
                found = iter_files(root, CSS_EXTENSIONS, ignore=merged)
                self.assertEqual(found, [root / "src" / "app.css"])

                result = scan_project_paths([root], ignore=merged)
                self.assertEqual(result.total_findings, 0)
            finally:
                os.chdir(prev_cwd)


if __name__ == "__main__":
    unittest.main()
