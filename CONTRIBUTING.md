# Contributing to qalam

Thank you for helping improve software quality, accessibility, and script dignity for people across MENA and Africa.

## Philosophy
- **Zero runtime dependencies.** Core modules rely exclusively on the Python 3.10+ standard library so `qalam` works reliably offline, in constrained humanitarian environments, and inside minimal CI containers.
- **Respect every script and locale.** We welcome expertise from speakers and maintainers of Arabic dialects, Tamazight (Tifinagh), Amharic/Tigrinya (Ge'ez), Kurdish (Sorani/Kurmanji), Persian, Urdu, Hebrew, Syriac, N'Ko, Thaana, Swahili, Hausa, Yoruba, Somali, French, and English.
- **Real engineering value.** Contributions should fix a real bug, improve correctness, add a meaningful localization rule, sharpen performance, or strengthen tests.

## Local Setup
```bash
python -m pip install -e ".[dev]"
python -m unittest discover -s tests -v
ruff check src tests
mypy src
```

## Areas Where Help Is Most Valuable
1. **Script & Unicode edge cases** (Arabic diacritics, Berber/Tifinagh variants, Ge'ez punctuation, N'Ko BiDi ordering).
2. **Plural & grammar rules** across Arabic (6 CLDR forms), French, Swahili, and regional languages.
3. **Calendar accuracy** (regional Hilal/Umm al-Qura offsets alongside tabular Hijri; Coptic calendar support alongside Ethiopian/Ge'ez).
4. **CSS/HTML/JSX RTL auditing** (Tailwind directional classes, SVG flipping hints, `dir="auto"` guidance).
5. **Real-world anonymized fixtures** from civic, education, health, and humanitarian apps.

## Pull Request Checklist
- Explain the real-world bug or user need your change addresses.
- Add or update unit tests in `tests/`.
- Keep changes focused and formatted with `ruff format`.
- Do not commit secrets, personal data, or generated build artifacts.
