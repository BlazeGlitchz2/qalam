"""Localization bundle auditor for placeholder parity, BiDi safety, digits, plurals, and scripts."""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

from .bidi import check_bidi_safety
from .normalize import detect_digit_styles
from .script_qa import audit_script_qa

_PLACEHOLDER_RE = re.compile(
    r"\{\{[^{}]+\}\}|\{[A-Za-z_][A-Za-z0-9_.-]*\}|%\([A-Za-z0-9_]+\)[sdif]|%(?:\d+\$)?[sdif]"
)

# Canonical Unicode CLDR cardinal plural category order
ALL_PLURAL_CATEGORIES = ("zero", "one", "two", "few", "many", "other")
_ALL_PLURAL_SET = frozenset(ALL_PLURAL_CATEGORIES)

# Arabic CLDR cardinal plural categories (retained for backwards compatibility)
ARABIC_PLURAL_FORMS = ALL_PLURAL_CATEGORIES

# CLDR cardinal plural categories per primary language subtag
CLDR_PLURAL_FORMS: dict[str, tuple[str, ...]] = {
    "am": ("one", "other"),
    "ar": ("zero", "one", "two", "few", "many", "other"),
    "en": ("one", "other"),
    "fa": ("one", "other"),
    "fr": ("one", "many", "other"),
    "ha": ("one", "other"),
    "he": ("one", "two", "many", "other"),
    "kab": ("one", "other"),
    "om": ("one", "other"),
    "so": ("one", "other"),
    "sw": ("one", "other"),
    "ti": ("one", "other"),
    "tr": ("one", "other"),
    "tzm": ("one", "other"),
    "ur": ("one", "other"),
    "yo": ("other",),
    "zgh": ("one", "other"),
}

_LANG_ALIASES: dict[str, str] = {
    "iw": "he",
    "in": "id",
}

_EVALUABLE_PLURAL_LANGS = frozenset({"am", "ar", "en", "fr", "kab", "sw", "ti", "tzm", "yo", "zgh"})


@dataclass(frozen=True)
class LocaleFinding:
    """Single localization audit finding."""

    code: str
    severity: str
    key: str
    message: str

    def to_dict(self) -> dict[str, Any]:
        """Serialize finding for JSON output."""
        return {
            "code": self.code,
            "severity": self.severity,
            "key": self.key,
            "message": self.message,
        }


def _normalize_lang_subtag(lang: str) -> str:
    subtag = lang.strip().lower().replace("_", "-").split("-", 1)[0]
    return _LANG_ALIASES.get(subtag, subtag)


def get_cldr_plural_forms(lang: str) -> tuple[str, ...] | None:
    """Return expected CLDR cardinal plural categories for ``lang``, or ``None`` if unknown."""
    return CLDR_PLURAL_FORMS.get(_normalize_lang_subtag(lang))


def _extract_cldr_operands(count: int | float | Decimal | str) -> tuple[Decimal, int, int, int]:
    """Return CLDR operands ``(n, i, v, f)`` for a numeric count."""
    if isinstance(count, bool):
        raise ValueError(f"Invalid numeric count for plural evaluation: {count!r}")
    try:
        dec = count if isinstance(count, Decimal) else Decimal(str(count).strip())
    except InvalidOperation as exc:
        raise ValueError(f"Invalid numeric count for plural evaluation: {count!r}") from exc
    if not dec.is_finite():
        raise ValueError(f"Plural count must be finite: {count!r}")

    abs_dec = abs(dec)
    fixed = format(abs_dec, "f")
    if "." in fixed:
        int_part, frac_part = fixed.split(".", 1)
        return abs_dec, int(int_part), len(frac_part), int(frac_part)
    return abs_dec, int(fixed), 0, 0


def select_plural_category(count: int | float | Decimal | str, lang: str) -> str:
    """Evaluate the Unicode CLDR cardinal plural category for ``count`` in ``lang``.

    Supports Arabic (``ar``), French (``fr``), Swahili (``sw``), Amharic (``am``),
    Tigrinya (``ti``), Central Atlas Tamazight (``tzm``), Standard Moroccan Tamazight
    (``zgh``), Kabyle (``kab``), English (``en``), and Yoruba (``yo``).
    """
    base = _normalize_lang_subtag(lang)
    if base not in _EVALUABLE_PLURAL_LANGS:
        supported = ", ".join(sorted(_EVALUABLE_PLURAL_LANGS))
        raise ValueError(
            f"Unsupported language for CLDR plural evaluation: {lang!r} (supported: {supported})"
        )

    n, i, v, f = _extract_cldr_operands(count)

    if base == "ar":
        if n == 0:
            return "zero"
        if n == 1:
            return "one"
        if n == 2:
            return "two"
        if f == 0 and 3 <= (i % 100) <= 10:
            return "few"
        if f == 0 and 11 <= (i % 100) <= 99:
            return "many"
        return "other"

    if base == "fr":
        if i in (0, 1):
            return "one"
        if i != 0 and (i % 1_000_000) == 0 and v == 0:
            return "many"
        return "other"

    if base in ("sw", "en"):
        return "one" if (i == 1 and v == 0) else "other"

    if base == "am":
        return "one" if (i == 0 or n == 1) else "other"

    if base == "ti":
        return "one" if (f == 0 and i in (0, 1)) else "other"

    if base == "tzm":
        return "one" if (f == 0 and (i in (0, 1) or 11 <= i <= 99)) else "other"

    if base == "zgh":
        return "one" if (f == 0 and i == 1) else "other"

    if base == "kab":
        return "one" if i in (0, 1) else "other"

    # base == "yo"
    return "other"


def flatten_messages(data: dict[str, Any], prefix: str = "") -> dict[str, str]:
    """Flatten nested JSON translation objects into dot-delimited string leaves."""
    flat: dict[str, str] = {}
    for key, value in data.items():
        full_key = f"{prefix}.{key}" if prefix else str(key)
        if isinstance(value, dict):
            flat.update(flatten_messages(value, prefix=full_key))
        elif isinstance(value, str):
            flat[full_key] = value
    return flat


def extract_placeholders(text: str) -> set[str]:
    """Extract format placeholders (``{name}``, ``{{count}}``, ``%s``, ``%(x)s``)."""
    return set(_PLACEHOLDER_RE.findall(text))


def _is_plural_group(value: dict[str, Any]) -> bool:
    child_keys = set(value.keys())
    if not child_keys or not (child_keys <= _ALL_PLURAL_SET):
        return False
    if not all(isinstance(v, str) for v in value.values()):
        return False
    return len(child_keys) >= 2 or "other" in child_keys


def check_plural_groups(
    data: dict[str, Any],
    *,
    target_lang: str = "ar",
    prefix: str = "",
) -> list[LocaleFinding]:
    """Check nested plural maps against CLDR cardinal plural categories for ``target_lang``."""
    base_lang = _normalize_lang_subtag(target_lang)
    expected = get_cldr_plural_forms(base_lang)
    findings: list[LocaleFinding] = []

    for key, value in data.items():
        full_key = f"{prefix}.{key}" if prefix else str(key)
        if not isinstance(value, dict):
            continue
        if _is_plural_group(value):
            child_keys = set(value.keys())
            if expected is None:
                if "other" not in child_keys:
                    findings.append(
                        LocaleFinding(
                            code="I18N_INCOMPLETE_PLURALS",
                            severity="warning",
                            key=full_key,
                            message="Plural group is missing mandatory CLDR category: other",
                        )
                    )
                continue

            missing = [form for form in expected if form not in child_keys]
            if missing:
                if base_lang == "ar":
                    findings.append(
                        LocaleFinding(
                            code="I18N_INCOMPLETE_ARABIC_PLURALS",
                            severity="warning",
                            key=full_key,
                            message=(
                                "Arabic plural group is missing CLDR category/categories: "
                                + ", ".join(missing)
                            ),
                        )
                    )
                else:
                    findings.append(
                        LocaleFinding(
                            code="I18N_INCOMPLETE_PLURALS",
                            severity="warning",
                            key=full_key,
                            message=(
                                f"Plural group for '{base_lang}' is missing CLDR "
                                f"category/categories: {', '.join(missing)}"
                            ),
                        )
                    )

            unexpected = [
                form
                for form in ALL_PLURAL_CATEGORIES
                if form in child_keys and form not in expected
            ]
            if unexpected:
                findings.append(
                    LocaleFinding(
                        code="I18N_UNEXPECTED_PLURAL_FORM",
                        severity="warning",
                        key=full_key,
                        message=(
                            f"Plural group for '{base_lang}' includes non-CLDR category/categories "
                            f"({', '.join(unexpected)}); expected: {', '.join(expected)}"
                        ),
                    )
                )
        else:
            findings.extend(check_plural_groups(value, target_lang=target_lang, prefix=full_key))

    return findings


def _collect_plural_leaf_keys(data: dict[str, Any], prefix: str = "") -> dict[str, str]:
    """Collect ``dot.key -> text`` for string leaves belonging to plural groups."""
    leaves: dict[str, str] = {}
    for key, value in data.items():
        full_key = f"{prefix}.{key}" if prefix else str(key)
        if not isinstance(value, dict):
            continue
        if _is_plural_group(value):
            for form, text in value.items():
                leaves[f"{full_key}.{form}"] = text
        else:
            leaves.update(_collect_plural_leaf_keys(value, prefix=full_key))
    return leaves


def _audit_target_string(
    key: str,
    tgt_val: str,
    *,
    target_lang: str,
    findings: list[LocaleFinding],
    bundle_digit_styles: set[str],
) -> None:
    if not tgt_val.strip():
        findings.append(
            LocaleFinding(
                code="I18N_EMPTY_VALUE",
                severity="error",
                key=key,
                message=f"Translation for '{key}' is empty or whitespace-only.",
            )
        )
        return

    bidi_report = check_bidi_safety(tgt_val, check_unisolated_tokens=False)
    for bidi_finding in bidi_report.findings:
        findings.append(
            LocaleFinding(
                code=bidi_finding.code,
                severity=bidi_finding.severity,
                key=key,
                message=bidi_finding.message,
            )
        )

    for script_finding in audit_script_qa(tgt_val, lang=target_lang):
        findings.append(
            LocaleFinding(
                code=script_finding.code,
                severity=script_finding.severity,
                key=key,
                message=script_finding.message,
            )
        )

    bundle_digit_styles.update(detect_digit_styles(tgt_val))


def audit_locale_pair(
    source: dict[str, Any],
    target: dict[str, Any],
    *,
    target_lang: str = "ar",
) -> list[LocaleFinding]:
    """Compare a source locale dictionary (e.g. English/French) against a target bundle.

    Checks:
      - Missing keys in target
      - Empty/whitespace-only translations
      - Placeholder mismatch between source and target
      - Dangerous BiDi controls or unclosed isolates in target values
      - Ethiopic and Amazigh (Tifinagh) script QA rules
      - Mixed decimal digit systems across the target bundle
      - CLDR plural-rule completeness and unexpected categories for ``target_lang``
    """
    src_flat = flatten_messages(source)
    tgt_flat = flatten_messages(target)
    findings: list[LocaleFinding] = []
    bundle_digit_styles: set[str] = set()
    audited_keys: set[str] = set()

    for key, src_val in src_flat.items():
        if key not in tgt_flat:
            findings.append(
                LocaleFinding(
                    code="I18N_MISSING_KEY",
                    severity="error",
                    key=key,
                    message=f"Translation key '{key}' is missing from target locale.",
                )
            )
            continue

        tgt_val = tgt_flat[key]
        audited_keys.add(key)
        _audit_target_string(
            key,
            tgt_val,
            target_lang=target_lang,
            findings=findings,
            bundle_digit_styles=bundle_digit_styles,
        )
        if not tgt_val.strip():
            continue

        src_ph = extract_placeholders(src_val)
        tgt_ph = extract_placeholders(tgt_val)
        if src_ph != tgt_ph:
            missing = sorted(src_ph - tgt_ph)
            extra = sorted(tgt_ph - src_ph)
            details: list[str] = []
            if missing:
                details.append(f"missing {missing}")
            if extra:
                details.append(f"unexpected {extra}")
            findings.append(
                LocaleFinding(
                    code="I18N_PLACEHOLDER_MISMATCH",
                    severity="error",
                    key=key,
                    message=f"Placeholder mismatch in '{key}': {'; '.join(details)}.",
                )
            )

    # Also validate extra plural branch values (e.g. Arabic few/many/two/zero) not in source
    for key, tgt_val in _collect_plural_leaf_keys(target).items():
        if key in audited_keys:
            continue
        _audit_target_string(
            key,
            tgt_val,
            target_lang=target_lang,
            findings=findings,
            bundle_digit_styles=bundle_digit_styles,
        )

    if len(bundle_digit_styles) > 1:
        findings.append(
            LocaleFinding(
                code="I18N_MIXED_DIGITS",
                severity="warning",
                key="<bundle>",
                message=(
                    "Target bundle mixes multiple decimal digit systems: "
                    + ", ".join(sorted(bundle_digit_styles))
                ),
            )
        )

    findings.extend(check_plural_groups(target, target_lang=target_lang))

    return findings
