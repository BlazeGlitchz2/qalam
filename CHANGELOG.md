# Changelog

All notable changes to `qalam` (`qalam-i18n`) will be documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- **Project configuration & CLI control flags (`qalam.config`, `qalam.scanner`, `qalam.cli`, `qalam.mcp`)**: Added `QalamConfig`, `ConfigError`, `discover_config_path`, and `load_config` supporting auto-discovered or explicit `.qalam.json` configuration (`ignore`, `scan_paths`, `default_lang`, `digits`, `fail_on`, `fsi`, `no_token_check`); added global `-V`/`--version`, `--config PATH`, `--no-config`, repeatable `--ignore PATTERN` (for `scan`, `audit-css`, and MCP `qalam_scan_project`/`qalam_audit_css`), and `--fail-on {any,error}` for gradual CI adoption.
- **Configuration, troubleshooting & contributor docs (`README.md`, `CONTRIBUTING.md`)**: Documented `.qalam.json` configuration, CLI flags, exit code semantics, Windows UTF-8 and CI troubleshooting, repository module map, coding/typing standards, and extension guides.
- **Zero-dependency MCP server adapter (`qalam.mcp`, `qalam mcp`)**: Added `QalamMcpServer`, `McpToolDefinition`, `MCP_TOOLS`, and the `qalam mcp [--root DIR]` CLI command implementing JSON-RPC 2.0 stdio transport (supporting both newline-delimited JSON and `Content-Length` framing) with workspace root containment (`--root`) and 8 MCP tools: `qalam_normalize`, `qalam_bidi_check`, `qalam_bidi_isolate`, `qalam_script_qa`, `qalam_audit_css`, `qalam_audit_i18n`, `qalam_convert_date`, and `qalam_scan_project`.
- **Shared scanning & atomic write module (`qalam.scanner`)**: Extracted `ProjectScanResult`, `scan_project_paths`, `process_markup_files`, `audit_and_fix_markup_content`, `iter_files`, `read_utf8_file`, and `atomic_write_text` so CLI and MCP share a single scanning/fixing path.
- **Large-bundle benchmark harness (`benchmarks/bench_large_bundles.py`, `tests/test_performance.py`)**: Added reproducible benchmarks and 10k+ key/entry scale tests covering JSON localization bundles (`en` -> `ar`/`am`/`fr`), gettext `.po`/`.pot` catalogs, BiDi checks, script profiling, CSS auditing, and project directory scans.
- **Gettext `.po`/`.pot` parsing & localization auditing (`qalam.locale_audit`, `qalam.cli`)**: Added `PoEntry`, `PoCatalog`, `parse_po`, `audit_po_catalog`, and `audit_po_text`; updated `qalam audit-i18n` to audit `.po` catalogs standalone (inferring language from the PO `Language` header) or against a `.po`/`.pot` source template for fuzzy flags, missing keys, placeholder parity, `Plural-Forms` `nplurals` and CLDR branch completeness, BiDi safety, mixed digits, and Ethiopic/Tifinagh script QA; also included `.po`/`.pot` files in `qalam scan`.
- **NGO & civic integration fixture repositories (`tests/fixtures/`, `tests/test_integration_ngo_civic.py`)**: Added realistic multi-locale JSON, PO/POT, HTML, and CSS fixture repositories (`civic_health_portal` and `ngo_aid_broken`) with end-to-end CLI integration tests covering `scan`, `audit-css`, `audit-i18n`, `--fix`, and exit codes.
- **Multi-language CLDR plural-rule validation (`qalam.locale_audit`)**: Added `CLDR_PLURAL_FORMS`, `get_cldr_plural_forms`, `select_plural_category`, and `check_plural_groups` supporting Arabic (`ar`), French (`fr`), Swahili (`sw`), Amharic (`am`), Tigrinya (`ti`), Tamazight (`tzm`, `zgh`, `kab`), English (`en`), Yoruba (`yo`), and additional regional languages, flagging missing or unexpected CLDR cardinal plural categories and validating extra plural branch values.
- **Ethiopian (Ethiopic/Ge'ez) & Amazigh (Tifinagh) script QA (`qalam.script_qa`)**: Added `audit_ethiopic_text`, `audit_tifinagh_text`, `audit_script_qa`, `ScriptFinding`, and the `qalam script-qa` CLI subcommand to catch orphan combining marks, Ethiopic punctuation spacing/mixing, mixed Ge'ez/Western numerals, dangling Tifinagh labialization (`ⵯ`) or joiner (`⵿`), unassigned Tifinagh code points, stray RTL directional marks in LTR scripts, and intra-word mixed-script tokens (also integrated into `audit_locale_pair`).
- **CLI `--fix` with atomic file writes**: `qalam audit-css --fix` and `qalam scan --fix` safely rewrite physical CSS declarations to logical properties (`fix_css`) and add/correct `dir="rtl"` on RTL HTML roots (`fix_html_markup`) via same-directory temporary files, preserving file permissions and line endings.
- **Public fixer APIs**: Exported `fix_css` and `fix_html_markup` from `qalam` (`qalam.css_audit`).

### Changed
- **Hot-path performance optimizations (`qalam.bidi`, `qalam.script_qa`, `qalam.normalize`, `qalam.locale_audit`, `qalam.css_audit`, `qalam.cli`)**: Replaced linear per-character range scans with precomputed script lookup maps + `Counter` in `profile_scripts`, added C-speed regex prefilters and `isascii()` fast paths for BiDi control checks (`check_bidi_controls`), digit detection (`update_digit_styles`), and Ethiopic/Tifinagh script QA, consolidated `audit_locale_pair` target traversal from three passes into one, added PO literal unescape fast paths, and unified `qalam scan` into a single directory walk and file read per file.

### Fixed
- **Hardened CLI error handling & exit codes**: Consistent exit code `2` with clear `Error:` messages on `stderr` for unreadable files, directory-vs-file mismatches, invalid UTF-8 inputs, and per-file JSON syntax errors, plus clean `BrokenPipeError` / `KeyboardInterrupt` handling.

## [0.1.0] - 2026-12-25

### Added
- **Unicode & Arabic normalization (`qalam.normalize`)**: Alef, Yeh/Alef Maksura, Ta Marbuta, and Hamza normalization; harakat (diacritics) and tatweel stripping; Eastern Arabic-Indic (`٠-٩`), Extended Arabic-Indic (`۰-۹`), and Western (`0-9`) digit conversion; invisible control/BiDi cleanup.
- **BiDi & Trojan Source safety (`qalam.bidi`)**: Detection of dangerous override/isolate controls, unbalanced directional isolates/embeddings, unisolated LTR tokens (URLs, emails, phone numbers, placeholders) embedded in RTL text, Unicode script profiling across MENA & Africa scripts (Arabic, Tifinagh, Ethiopic/Ge'ez, Hebrew, Syriac, N'Ko, Thaana, Coptic, Latin), and safe FSI/PDI wrapping (`isolate_ltr_tokens`).
- **RTL CSS/markup auditor (`qalam.css_audit`)**: Static detection of physical directional properties (`margin-left`, `padding-right`, `left`, `right`, `border-left`, `text-align: left`, `float`, corner radii, etc.) with CSS Logical Property replacements and HTML `dir`/`lang` attribute checks.
- **Localization bundle auditor (`qalam.locale_audit`)**: Placeholder parity checks (`{name}`, `{{count}}`, `%s`, `%(x)s`), empty/untranslated key warnings, mixed digit system detection, and Arabic 6-form plural completeness hints.
- **Offline multi-calendar converter (`qalam.calendars`)**: Exact JDN-based Gregorian ↔ Islamic (tabular Hijri) ↔ Ethiopian (Ge'ez) conversions with zero network or third-party dependencies.
- **CLI (`qalam`)**: Subcommands `normalize`, `bidi-check`, `bidi-isolate`, `audit-css`, `audit-i18n`, `date`, and `scan` with JSON output and CI-friendly exit codes.
- **Automated unit test suite (`tests/`)** using stdlib `unittest` (also `pytest`-compatible).
- **CI workflow (`.github/workflows/ci.yml`)**, `CONTRIBUTING.md`, MIT `LICENSE`, and `pyproject.toml`.
