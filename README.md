# qalam

**Zero-dependency RTL, BiDi, Arabic/African-script normalization, localization QA, and offline multi-calendar toolkit for MENA and Africa.**

Every day, millions of people across the Middle East, North Africa, and Sub-Saharan Africa rely on digital health portals, education platforms, civic services, and humanitarian apps that silently break on right-to-left (RTL) layouts, mixed Arabic/French/English text, inconsistent Unicode normalization, and Western-only calendar assumptions.

`qalam` ("pen" in Arabic, Swahili, and many regional languages) gives developers, NGOs, and civic-tech teams a fast, offline, zero-dependency Python library and CLI to catch and fix those bugs before they reach users. And is super user-friendly and lightweight to deploy no matter the device and is made to run on nearly any device running Windows 7 or later or has a Up-To-Date python version.

## Why `qalam`?
- **Zero runtime dependencies** — pure Python 3.10+ standard library; works offline, on low-end machines, and inside minimal CI containers.
- **Built for real regional scripts** — profiles and audits Arabic, Tifinagh (Tamazight/Amazigh), Ethiopic/Ge'ez (Amharic/Tigrinya), Hebrew, Syriac, N'Ko, Thaana, Coptic, and Latin text.
- **Protects users from BiDi & Trojan Source bugs** — detects unbalanced directional controls, dangerous overrides (`U+202A–U+202E`), and unisolated phone numbers, URLs, emails, and template placeholders inside RTL strings.
- **Catches RTL layout bugs early** — audits CSS/SCSS files for physical properties (`margin-left`, `padding-right`, `text-align: left`, corner radii) and proposes exact CSS Logical Property fixes (`margin-inline-start`, etc.), plus HTML `dir`/`lang` checks.
- **Audits localization bundles** — checks JSON and gettext `.po`/`.pot` catalogs for placeholder parity, empty/untranslated/fuzzy strings, mixed Eastern/Western digit styles, CLDR plural-rule completeness (Arabic, French, Swahili, Amharic, Tigrinya, Tamazight, and more), and Ethiopic/Tifinagh script QA rules.
- **Offline multi-calendar support** — exact JDN-based conversions between **Gregorian**, **Islamic (tabular Hijri)**, and **Ethiopian (Ge'ez)** calendars with zero external API calls.

## Installation

From this repository (editable dev install):

```bash
python -m pip install -e ".[dev]"
```

Or run directly with no installation at all:

```bash
PYTHONPATH=src python -m qalam --help
```

## Quickstart

### 1. Normalize Arabic text & digits
```bash
qalam normalize --digits western --strip-diacritics "مَرْحَبًا بِكُمْ ١٢٣ — أُفُقٌ جَدِيدٌ"
# مرحبا بكم 123 — افق جديد
```

### 2. Check BiDi safety & profile scripts
```bash
qalam bidi-check "اتصل على +212-600-000000 أو زر https://example.org"
qalam bidi-isolate "اتصل على +212-600-000000 أو زر https://example.org"
```

### 3. Audit (and auto-fix) CSS for RTL logical properties & HTML for `dir`/`lang`
```bash
qalam audit-css src/styles/
qalam audit-css --fix src/styles/
qalam audit-css --json src/styles/app.css
```

### 4. Audit localization JSON or gettext PO bundles
```bash
qalam audit-i18n --source locales/en.json --target locales/ar.json --lang ar
qalam audit-i18n --source locales/en.json --target locales/fr.json --lang fr
qalam audit-i18n --source locales/en.json --target locales/sw.json --lang sw
qalam audit-i18n --target locales/ar.po
qalam audit-i18n --source locales/messages.pot --target locales/sw.po
```

### 5. Run Ethiopic & Amazigh (Tifinagh) script QA
```bash
qalam script-qa --lang am "ሰላም፣ እንዴት ነህ።"
qalam script-qa --lang zgh "ⵜⴰⵎⴰⵣⵉⵖⵜ"
```

### 6. Convert dates across Gregorian, Hijri, and Ethiopian calendars offline
```bash
qalam date --from gregorian 2024-09-11
# gregorian: 2024-09-11
# hijri:     1446-03-07 (Rabi' al-Awwal)
# ethiopian: 2017-01-01 (Meskerem)
```

### 7. Scan an entire project directory in CI
```bash
qalam scan .
qalam scan --fix .
qalam scan --ignore tests/fixtures --ignore "*.min.css" --fail-on error .
```

### 8. Run as a zero-dependency MCP server for AI coding assistants
```bash
qalam mcp --root .
```

Example MCP client configuration (`mcpServers`):

```json
{
  "mcpServers": {
    "qalam": {
      "command": "qalam",
      "args": ["mcp", "--root", "."]
    }
  }
}
```

Exposes 8 tools over JSON-RPC 2.0 stdio (supporting both newline-delimited JSON and `Content-Length` framing): `qalam_normalize`, `qalam_bidi_check`, `qalam_bidi_isolate`, `qalam_script_qa`, `qalam_audit_css`, `qalam_audit_i18n`, `qalam_convert_date`, and `qalam_scan_project` (with `--root` confining file paths to the workspace, plus optional `ignore` patterns on CSS/project scans).

## Configuration & Flags

`qalam` works out of the box with zero configuration, or you can store project defaults in a `.qalam.json` file in your repository root (auto-discovered by walking upward up to `.git`). Explicit CLI flags always override `.qalam.json`, and `--ignore` patterns are merged.

Example `.qalam.json`:

```json
{
  "ignore": ["tests/fixtures", "vendor/**", "*.min.css"],
  "scan_paths": ["src", "public"],
  "default_lang": "ar",
  "digits": "western",
  "fail_on": "any",
  "fsi": false,
  "no_token_check": false
}
```

### Global & Common CLI Flags
| Flag | Applies to | Description |
| :--- | :--- | :--- |
| `-V`, `--version` | top-level | Print the installed `qalam` version and exit. |
| `--config PATH` | top-level / subcommands | Load configuration from a specific `.qalam.json` file. |
| `--no-config` | top-level / subcommands | Disable `.qalam.json` auto-discovery. |
| `--ignore PATTERN` | `scan`, `audit-css` | Repeatable directory name, relative path, or glob to exclude. |
| `--fail-on {any,error}` | `scan`, `audit-css`, `audit-i18n`, `bidi-check`, `script-qa` | Exit `1` on any finding (`any`, default) or only on `error`-severity findings (`error`). |
| `--json` | check commands & `date` | Emit machine-readable JSON on `stdout`. |
| `--fix` | `scan`, `audit-css` | Atomically rewrite physical CSS declarations and RTL HTML `dir` attributes. |

Exit codes:
- `0` — clean (no findings, or only `warning` findings when `--fail-on error` is active)
- `1` — one or more findings matching the `--fail-on` threshold
- `2` — invalid arguments, invalid `.qalam.json`, or I/O / parse error

## Troubleshooting
- **Garbled Arabic/Ethiopic/Tifinagh output in Windows terminals:** Run with `PYTHONUTF8=1` (or `chcp 65001` in `cmd.exe`) so Python stdout/stdin use UTF-8 instead of a legacy Windows code page.
- **CI fails on intentional test fixtures or third-party CSS:** Pass `--ignore tests/fixtures --ignore "*.min.css"` or add them to `"ignore"` in `.qalam.json`.
- **Adopting `qalam` gradually on a legacy codebase:** Use `--fail-on error` (or `"fail_on": "error"` in `.qalam.json`) so critical issues (Trojan Source BiDi overrides, missing translation keys, placeholder mismatches) fail CI while warnings are still printed for cleanup.
- **`--source is required` or `source and target must use the same format`:** JSON localization audits require both `--source` and `--target` `.json` files. Gettext `.po` catalogs can be audited standalone (`qalam audit-i18n --target ar.po`) or paired with a `.pot`/`.po` template.
- **Config validation errors (`exit 2`):** `qalam` rejects unknown keys or invalid types in `.qalam.json` to catch typos early. Valid keys are `ignore`, `scan_paths`, `default_lang`, `digits`, `fail_on`, `fsi`, and `no_token_check`.
- **MCP tool returns `path ... escapes configured root`:** When running `qalam mcp --root <dir>`, all `path`/`paths`/`source_path`/`target_path` arguments must resolve inside `<dir>`. Pass inline `content`/`text` or expand `--root` to the workspace root.

## Python API

```python
from qalam import (
    QalamMcpServer,
    audit_css,
    audit_html_markup,
    audit_locale_pair,
    audit_po_text,
    audit_script_qa,
    check_bidi_safety,
    convert_date,
    fix_css,
    fix_html_markup,
    get_cldr_plural_forms,
    isolate_ltr_tokens,
    normalize_arabic,
    parse_po,
    profile_scripts,
    select_plural_category,
)

text = normalize_arabic("مَرْحَبًا بِكُمْ ٢٠٢٦", digits="western")
report = check_bidi_safety("الرقم +20-100-000000 متاح لـ {user}")
safe = isolate_ltr_tokens("الرقم +20-100-000000 متاح لـ {user}")
dates = convert_date("2024-09-11", source="gregorian")
cat = select_plural_category(5, "ar")  # "few"
```

## Supported Scripts in Profiler
| Script | Region / Languages |
| :--- | :--- |
| Arabic | MENA, Sahel, Horn of Africa (Arabic, Sorani Kurdish, Persian, Urdu, Ajami) |
| Tifinagh | North Africa & Sahel (Tamazight / Amazigh) |
| Ethiopic (Ge'ez) | East Africa (Amharic, Tigrinya, Ge'ez) |
| N'Ko | West Africa (Manding languages) |
| Coptic | Egypt (liturgical & heritage texts) |
| Syriac | Levant & Mesopotamia |
| Hebrew | MENA |
| Thaana | Indian Ocean / Arabic-adjacent RTL |
| Latin | French, English, Swahili, Hausa, Yoruba, Somali, Turkish, Kurdish Kurmanji |

## Development & Testing

```bash
python -m unittest discover -s tests -v
ruff check src tests
ruff format --check src tests
mypy src
python benchmarks/bench_large_bundles.py
```

## License

MIT — see [LICENSE](LICENSE). Built to stay free, auditable, and accessible for everyone.
