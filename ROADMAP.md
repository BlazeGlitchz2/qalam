# Track 2 Open-Source Tool Roadmap

Status: ACTIVE

## Project Identity
- **Name:** `qalam` (`qalam-i18n`)
- **Type:** CLI + zero-dependency Python Library (MCP-server ready roadmap)
- **Language / Runtime:** Python 3.10+ (stdlib only in runtime)
- **License:** MIT (OSI-approved)
- **Repository URL:** _TBD (local-first until user publishes)_
- **One-line value proposition:** Open-source RTL, BiDi, Arabic/African-script normalization, localization QA, and offline Hijri/Ethiopian/Gregorian calendar toolkit helping developers, NGOs, and civic teams ship trustworthy multilingual apps across MENA and Africa.

## v0.1.0 MVP
- [x] Initialize repository structure, package manifest, LICENSE, and `.gitignore`
- [x] Implement core command / API end-to-end (`normalize`, `bidi`, `css_audit`, `locale_audit`, `calendars`, `cli`)
- [x] Add automated unit tests covering core happy path and primary error cases (`tests/`)
- [x] Add basic linter and formatter configuration matching language conventions (`ruff` + `mypy` in `pyproject.toml`)
- [x] Write concise `README.md` with install, quickstart, and usage examples

## v0.2.0 Reliability & Tests
- [ ] Run full automated test, lint, and typecheck suite locally and fix any edge cases discovered
- [ ] Add integration tests covering real-world NGO/civic JSON, PO, HTML, and CSS fixture repositories
- [ ] Harden error messages, exit codes, and CLI `--fix` atomic file writes
- [ ] Benchmark scanning speed on large localization bundles (10k+ keys) and optimize hot paths
- [ ] Add Arabic/French/Swahili plural-rule validation (CLDR categories) and Ethiopian/Amazigh script QA rules
- [ ] Add optional MCP server adapter exposing `qalam` checks to AI coding assistants
- [ ] Document troubleshooting, configuration flags, and expand `CONTRIBUTING.md`

## Launch Checklist
- [ ] Verify OSI license header/file and clean git history (no secrets or temp files)
- [ ] Cut tagged `v0.1.0` release notes and changelog
- [ ] Publish package dry-run check (`python -m build`)
- [ ] Prepare concise Show HN / Reddit / GitHub Discussions launch post draft
- [ ] Set up issue and PR templates in `.github/`
