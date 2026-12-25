"""Localization bundle auditor for placeholder parity, BiDi safety, digits, and plurals."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from .bidi import check_bidi_safety
from .normalize import detect_digit_styles

_PLACEHOLDER_RE = re.compile(
    r"\{\{[^{}]+\}\}|\{[A-Za-z_][A-Za-z0-9_.-]*\}|%\([A-Za-z0-9_]+\)[sdif]|%(?:\d+\$)?[sdif]"
)

# Arabic CLDR cardinal plural categories
ARABIC_PLURAL_FORMS = ("zero", "one", "two", "few", "many", "other")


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


def _check_arabic_plural_groups(data: dict[str, Any], prefix: str = "") -> list[LocaleFinding]:
    """Check nested plural maps for missing Arabic CLDR plural categories."""
    findings: list[LocaleFinding] = []
    plural_keys = set(ARABIC_PLURAL_FORMS)

    for key, value in data.items():
        full_key = f"{prefix}.{key}" if prefix else str(key)
        if not isinstance(value, dict):
            continue
        child_keys = set(value.keys())
        # Heuristic: treat dicts whose keys are a subset of plural forms with {"one", "other"}
        if (
            child_keys
            and child_keys <= plural_keys
            and "other" in child_keys
            and len(child_keys) >= 2
        ):
            missing = [form for form in ARABIC_PLURAL_FORMS if form not in child_keys]
            if missing:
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
            findings.extend(_check_arabic_plural_groups(value, prefix=full_key))

    return findings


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
      - Mixed decimal digit systems across the target bundle
      - Incomplete Arabic CLDR 6-category plural groups (when ``target_lang`` starts with ``ar``)
    """
    src_flat = flatten_messages(source)
    tgt_flat = flatten_messages(target)
    findings: list[LocaleFinding] = []
    bundle_digit_styles: set[str] = set()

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
        if not tgt_val.strip():
            findings.append(
                LocaleFinding(
                    code="I18N_EMPTY_VALUE",
                    severity="error",
                    key=key,
                    message=f"Translation for '{key}' is empty or whitespace-only.",
                )
            )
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

        bundle_digit_styles.update(detect_digit_styles(tgt_val))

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

    if target_lang.lower().split("-", 1)[0] == "ar":
        findings.extend(_check_arabic_plural_groups(target))

    return findings
