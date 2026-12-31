# Contributing to qalam

Thank you for helping improve software quality, accessibility, and script dignity for people across MENA and Africa.

## Philosophy
- **Zero runtime dependencies.** Core modules in `src/qalam/` rely exclusively on the Python 3.10+ standard library so `qalam` works reliably offline, in constrained humanitarian environments, and inside minimal CI containers. (Notice: Python 3.10 does not ship `tomllib` in stdlib, so keep runtime code compatible with 3.10.)
- **Respect every script and locale.** We welcome expertise from speakers and maintainers of Arabic dialects, Tamazight (Tifinagh), Amharic/Tigrinya (Ge'ez), Kurdish (Sorani/Kurmanji), Persian, Urdu, Hebrew, Syriac, N'Ko, Thaana, Swahili, Hausa, Yoruba, Somali, French, and English.
- **Real engineering value.** Contributions should fix a real bug, improve correctness, add a meaningful localization rule, sharpen performance, or strengthen tests.

## Local Setup & Verification
```bash
python -m pip install -e ".[dev]"
pytest -v
python -m unittest discover -s tests -v
ruff check src tests benchmarks
ruff format --check src tests benchmarks
mypy src
qalam scan src tests benchmarks README.md
```

To benchmark large 10k+ localization bundles before and after hot-path changes:
```bash
python benchmarks/bench_large_bundles.py
```

## Architecture & Module Map
| Module / Path | Responsibility |
| :--- | :--- |
| `src/qalam/normalize.py` | Arabic letter normalization, harakat/tatweel stripping, digit conversion (`٠-٩`, `۰-۹`, `0-9`), BiDi control cleanup. |
| `src/qalam/bidi.py` | Trojan Source / directional control checks, script profiling, unisolated LTR token detection and LRI/FSI wrapping. |
| `src/qalam/script_qa.py` | Ethiopic (Amharic/Tigrinya) and Amazigh (Tifinagh) orthography, punctuation, numeral, and mixed-script QA rules. |
| `src/qalam/css_audit.py` | Static RTL CSS/SCSS physical property auditing + logical property fixers; HTML `dir`/`lang` auditing and fixing. |
| `src/qalam/locale_audit.py` | JSON and gettext `.po`/`.pot` auditing, placeholder parity, CLDR plural rules, digit consistency, and script QA integration. |
| `src/qalam/calendars.py` | Exact JDN-based conversions across Gregorian, tabular Islamic (Hijri), and Ethiopian (Ge'ez) calendars. |
| `src/qalam/config.py` | `.qalam.json` discovery, schema validation, and CLI config resolution. |
| `src/qalam/scanner.py` | Deterministic file traversal, `--ignore` pattern filtering, single-pass project scanning, and atomic UTF-8 file writes. |
| `src/qalam/cli.py` | `qalam` CLI parser, `--config`/`--fail-on`/`--ignore` wiring, JSON output, and consistent exit codes (`0`/`1`/`2`). |
| `src/qalam/mcp.py` | Zero-dependency JSON-RPC 2.0 stdio MCP server exposing `qalam` tools with optional `--root` containment. |
| `tests/fixtures/` | Realistic civic and NGO localization/markup fixture repositories used by integration tests. |

## Coding Standards
- **Python 3.10+ strict typing:** `mypy src` runs in `strict = true` mode. Annotate all new functions, methods, and module constants.
- **Formatting & linting:** Match `ruff` rules in `pyproject.toml` (`line-length = 100`, `select = ["E", "F", "I", "N", "W", "UP", "B", "SIM"]`). Run `ruff format` before committing.
- **Safe file handling:** Any in-place `--fix` functionality must use `atomic_write_text` (same-directory temp file + `os.replace`) and preserve permissions and line endings.
- **Self-clean repo:** Documentation and test files must pass `qalam scan src tests benchmarks README.md` (tests that intentionally test dangerous BiDi overrides should construct those characters via Python escapes like `\u202e` rather than raw literal control characters).

## Areas Where Help Is Most Valuable
1. **Adding CLDR plural rules (`src/qalam/locale_audit.py`):** Extend `CLDR_PLURAL_FORMS` and `select_plural_category` with verified CLDR cardinal rules and add tests in `tests/test_locale_audit.py`.
2. **Script & Unicode edge cases (`src/qalam/script_qa.py`, `src/qalam/bidi.py`):** Arabic diacritics, Berber/Tifinagh variants, Ge'ez punctuation, N'Ko BiDi ordering, Ajami scripts.
3. **Calendar accuracy (`src/qalam/calendars.py`):** Coptic calendar support alongside Ethiopian/Ge'ez; optional regional Hilal/Umm al-Qura offsets alongside tabular Hijri.
4. **CSS/HTML/JSX RTL auditing (`src/qalam/css_audit.py`):** Logical shorthand handling, Tailwind directional classes, SVG flipping hints, `dir="auto"` guidance.
5. **Real-world anonymized fixtures (`tests/fixtures/`):** Small anonymized civic, education, health, and humanitarian bundles demonstrating real localization/RTL bugs.

## Pull Request Checklist
- Explain the real-world bug or user need your change addresses.
- Add or update unit/integration tests in `tests/`.
- Verify `ruff check`, `ruff format --check`, `mypy src`, `pytest -v`, and `qalam scan src tests benchmarks README.md` all pass.
- Do not commit secrets, personal data, or generated build artifacts.
