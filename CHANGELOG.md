# Changelog

All notable changes to `qalam` (`qalam-i18n`) will be documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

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
