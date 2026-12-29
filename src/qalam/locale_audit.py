"""Localization bundle auditor for placeholder parity, BiDi safety, digits, plurals, and scripts."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

from .bidi import check_bidi_controls
from .normalize import update_digit_styles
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

_PO_MSGSTR_PLURAL_RE = re.compile(r'^msgstr\[(\d+)\]\s+(".*")$')
_PO_NPLURALS_RE = re.compile(r"\bnplurals\s*=\s*(\d+)\b")
_PO_SIMPLE_ESCAPES: dict[str, str] = {
    "a": "\a",
    "b": "\b",
    "f": "\f",
    "n": "\n",
    "r": "\r",
    "t": "\t",
    "v": "\v",
    "\\": "\\",
    '"': '"',
    "'": "'",
}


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


@dataclass(frozen=True)
class PoEntry:
    """Single entry parsed from a gettext ``.po`` or ``.pot`` catalog."""

    msgid: str
    msgstr: str = ""
    msgid_plural: str = ""
    msgstr_plural: dict[int, str] = field(default_factory=dict)
    msgctxt: str = ""
    flags: tuple[str, ...] = ()
    line: int = 1

    @property
    def key(self) -> str:
        """Return unique identifier combining ``msgctxt`` and ``msgid``."""
        return f"{self.msgctxt}::{self.msgid}" if self.msgctxt else self.msgid


@dataclass(frozen=True)
class PoCatalog:
    """Parsed gettext ``.po`` catalog with header metadata and message entries."""

    headers: dict[str, str]
    entries: list[PoEntry]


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


def _flatten_into(data: dict[str, Any], prefix: str, out: dict[str, str]) -> None:
    for key, value in data.items():
        full_key = f"{prefix}.{key}" if prefix else str(key)
        if isinstance(value, dict):
            _flatten_into(value, full_key, out)
        elif isinstance(value, str):
            out[full_key] = value


def flatten_messages(data: dict[str, Any], prefix: str = "") -> dict[str, str]:
    """Flatten nested JSON translation objects into dot-delimited string leaves."""
    flat: dict[str, str] = {}
    _flatten_into(data, prefix, flat)
    return flat


def extract_placeholders(text: str) -> set[str]:
    """Extract format placeholders (``{name}``, ``{{count}}``, ``%s``, ``%(x)s``)."""
    if "{" not in text and "%" not in text:
        return set()
    return set(_PLACEHOLDER_RE.findall(text))


def _is_plural_group(value: dict[str, Any]) -> bool:
    child_keys = set(value.keys())
    if not child_keys or not (child_keys <= _ALL_PLURAL_SET):
        return False
    if not all(isinstance(v, str) for v in value.values()):
        return False
    return len(child_keys) >= 2 or "other" in child_keys


def _validate_plural_group(
    full_key: str,
    value: dict[str, Any],
    *,
    base_lang: str,
    expected: tuple[str, ...] | None,
    findings: list[LocaleFinding],
) -> None:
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
        return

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
        form for form in ALL_PLURAL_CATEGORIES if form in child_keys and form not in expected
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


def _walk_target_bundle(
    data: dict[str, Any],
    *,
    base_lang: str,
    expected: tuple[str, ...] | None,
    prefix: str,
    flat: dict[str, str],
    plural_leaves: dict[str, str],
    plural_findings: list[LocaleFinding],
) -> None:
    for key, value in data.items():
        full_key = f"{prefix}.{key}" if prefix else str(key)
        if isinstance(value, str):
            flat[full_key] = value
        elif isinstance(value, dict):
            if _is_plural_group(value):
                for form, text in value.items():
                    leaf_key = f"{full_key}.{form}"
                    flat[leaf_key] = text
                    plural_leaves[leaf_key] = text
                _validate_plural_group(
                    full_key,
                    value,
                    base_lang=base_lang,
                    expected=expected,
                    findings=plural_findings,
                )
            else:
                _walk_target_bundle(
                    value,
                    base_lang=base_lang,
                    expected=expected,
                    prefix=full_key,
                    flat=flat,
                    plural_leaves=plural_leaves,
                    plural_findings=plural_findings,
                )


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
            _validate_plural_group(
                full_key,
                value,
                base_lang=base_lang,
                expected=expected,
                findings=findings,
            )
        else:
            findings.extend(check_plural_groups(value, target_lang=target_lang, prefix=full_key))

    return findings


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

    for bidi_finding in check_bidi_controls(tgt_val):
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

    update_digit_styles(tgt_val, bundle_digit_styles)


def _check_placeholder_parity(
    key: str,
    src_ph: set[str],
    tgt_ph: set[str],
    findings: list[LocaleFinding],
    *,
    required_src_ph: set[str] | None = None,
) -> None:
    expected_ph = src_ph if required_src_ph is None else required_src_ph
    missing = sorted(expected_ph - tgt_ph)
    extra = sorted(tgt_ph - src_ph)
    if not missing and not extra:
        return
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


def _unescape_po_literal(quoted: str, *, line_no: int) -> str:
    stripped = quoted.strip()
    if len(stripped) < 2 or stripped[0] != '"' or stripped[-1] != '"':
        raise ValueError(f"line {line_no}: expected quoted PO string literal")
    raw = stripped[1:-1]
    if "\\" not in raw:
        return raw
    out: list[str] = []
    idx = 0
    length = len(raw)
    while idx < length:
        ch = raw[idx]
        if ch == "\\" and idx + 1 < length:
            nxt = raw[idx + 1]
            out.append(_PO_SIMPLE_ESCAPES.get(nxt, nxt))
            idx += 2
        else:
            out.append(ch)
            idx += 1
    return "".join(out)


def _parse_po_headers(header_text: str) -> dict[str, str]:
    headers: dict[str, str] = {}
    for raw_line in header_text.splitlines():
        if ":" not in raw_line:
            continue
        name, value = raw_line.split(":", 1)
        key = name.strip()
        if key:
            headers[key] = value.strip()
    return headers


def _get_po_header(headers: dict[str, str], target_name: str) -> str:
    target_lower = target_name.lower()
    for name, value in headers.items():
        if name.lower() == target_lower:
            return value
    return ""


def parse_po(content: str) -> PoCatalog:
    """Parse a gettext ``.po`` or ``.pot`` file into headers and ``PoEntry`` items."""
    headers: dict[str, str] = {}
    entries: list[PoEntry] = []

    has_msgid = False
    entry_line = 1
    msgctxt_parts: list[str] = []
    msgid_parts: list[str] = []
    msgid_plural_parts: list[str] = []
    msgstr_parts: list[str] = []
    msgstr_plural_parts: dict[int, list[str]] = {}
    flags: list[str] = []
    active_field: str | tuple[str, int] | None = None

    def _flush_entry() -> None:
        nonlocal has_msgid, entry_line, active_field
        if not has_msgid:
            flags.clear()
            active_field = None
            return

        msgid = "".join(msgid_parts)
        msgctxt = "".join(msgctxt_parts)
        msgid_plural = "".join(msgid_plural_parts)
        msgstr = "".join(msgstr_parts)
        msgstr_plural = {idx: "".join(parts) for idx, parts in msgstr_plural_parts.items()}

        if msgid == "" and not msgctxt and not msgid_plural:
            headers.update(_parse_po_headers(msgstr))
        else:
            entries.append(
                PoEntry(
                    msgid=msgid,
                    msgstr=msgstr,
                    msgid_plural=msgid_plural,
                    msgstr_plural=msgstr_plural,
                    msgctxt=msgctxt,
                    flags=tuple(flags),
                    line=entry_line,
                )
            )

        has_msgid = False
        entry_line = 1
        msgctxt_parts.clear()
        msgid_parts.clear()
        msgid_plural_parts.clear()
        msgstr_parts.clear()
        msgstr_plural_parts.clear()
        flags.clear()
        active_field = None

    def _append_to_active(text: str, *, line_no: int) -> None:
        if active_field == "msgctxt":
            msgctxt_parts.append(text)
        elif active_field == "msgid":
            msgid_parts.append(text)
        elif active_field == "msgid_plural":
            msgid_plural_parts.append(text)
        elif active_field == "msgstr":
            msgstr_parts.append(text)
        elif isinstance(active_field, tuple) and active_field[0] == "msgstr_plural":
            msgstr_plural_parts[active_field[1]].append(text)
        else:
            raise ValueError(f"line {line_no}: unexpected quoted string without PO keyword")

    for line_no, raw_line in enumerate(content.splitlines(), start=1):
        stripped = raw_line.strip()
        if not stripped:
            _flush_entry()
            continue

        if stripped.startswith("#~"):
            # Obsolete gettext entries are excluded from active catalog checks.
            continue

        if stripped.startswith("#"):
            if stripped.startswith("#,"):
                for flag in stripped[2:].split(","):
                    cleaned = flag.strip()
                    if cleaned:
                        flags.append(cleaned)
            continue

        if stripped.startswith('"'):
            _append_to_active(_unescape_po_literal(stripped, line_no=line_no), line_no=line_no)
            continue

        if stripped.startswith("msgctxt "):
            if has_msgid:
                _flush_entry()
            active_field = "msgctxt"
            msgctxt_parts.append(_unescape_po_literal(stripped[len("msgctxt ") :], line_no=line_no))
            continue

        if stripped.startswith("msgid "):
            if has_msgid:
                _flush_entry()
            has_msgid = True
            entry_line = line_no
            active_field = "msgid"
            msgid_parts.append(_unescape_po_literal(stripped[len("msgid ") :], line_no=line_no))
            continue

        if stripped.startswith("msgid_plural "):
            if not has_msgid:
                raise ValueError(f"line {line_no}: msgid_plural must follow msgid")
            active_field = "msgid_plural"
            msgid_plural_parts.append(
                _unescape_po_literal(stripped[len("msgid_plural ") :], line_no=line_no)
            )
            continue

        if stripped.startswith("msgstr "):
            if not has_msgid:
                raise ValueError(f"line {line_no}: msgstr must follow msgid")
            active_field = "msgstr"
            msgstr_parts.append(_unescape_po_literal(stripped[len("msgstr ") :], line_no=line_no))
            continue

        plural_match = _PO_MSGSTR_PLURAL_RE.match(stripped)
        if plural_match is not None:
            if not has_msgid:
                raise ValueError(f"line {line_no}: msgstr[N] must follow msgid")
            idx = int(plural_match.group(1))
            active_field = ("msgstr_plural", idx)
            msgstr_plural_parts.setdefault(idx, []).append(
                _unescape_po_literal(plural_match.group(2), line_no=line_no)
            )
            continue

        raise ValueError(f"line {line_no}: unrecognized PO directive: {stripped}")

    _flush_entry()
    return PoCatalog(headers=headers, entries=entries)


def audit_po_catalog(
    target: PoCatalog,
    *,
    source: PoCatalog | None = None,
    target_lang: str | None = None,
) -> list[LocaleFinding]:
    """Audit a parsed gettext ``.po`` catalog (and optional source ``.po``/``.pot``)."""
    lang = target_lang.strip() if target_lang and target_lang.strip() else ""
    if not lang:
        lang = _get_po_header(target.headers, "Language") or "ar"

    base_lang = _normalize_lang_subtag(lang)
    expected_plurals = get_cldr_plural_forms(base_lang)
    findings: list[LocaleFinding] = []
    bundle_digit_styles: set[str] = set()

    plural_header = _get_po_header(target.headers, "Plural-Forms")
    if plural_header and expected_plurals is not None:
        np_match = _PO_NPLURALS_RE.search(plural_header)
        if np_match is not None and int(np_match.group(1)) != len(expected_plurals):
            code = (
                "I18N_INCOMPLETE_ARABIC_PLURALS" if base_lang == "ar" else "I18N_INCOMPLETE_PLURALS"
            )
            findings.append(
                LocaleFinding(
                    code=code,
                    severity="warning",
                    key="<header>",
                    message=(
                        f"PO Plural-Forms declares nplurals={np_match.group(1)}, "
                        f"expected {len(expected_plurals)} for '{base_lang}' "
                        f"({', '.join(expected_plurals)})."
                    ),
                )
            )

    for entry in target.entries:
        if "fuzzy" in entry.flags:
            findings.append(
                LocaleFinding(
                    code="I18N_FUZZY_TRANSLATION",
                    severity="warning",
                    key=entry.key,
                    message=f"Translation for '{entry.key}' is marked fuzzy and needs review.",
                )
            )

        if not entry.msgid_plural:
            _audit_target_string(
                entry.key,
                entry.msgstr,
                target_lang=lang,
                findings=findings,
                bundle_digit_styles=bundle_digit_styles,
            )
            if entry.msgstr.strip() and (
                "{" in entry.msgid
                or "%" in entry.msgid
                or "{" in entry.msgstr
                or "%" in entry.msgstr
            ):
                _check_placeholder_parity(
                    entry.key,
                    extract_placeholders(entry.msgid),
                    extract_placeholders(entry.msgstr),
                    findings,
                )
            continue

        expected_count = (
            len(expected_plurals)
            if expected_plurals is not None
            else max(len(entry.msgstr_plural), 1)
        )
        missing_indices = [idx for idx in range(expected_count) if idx not in entry.msgstr_plural]
        if missing_indices:
            code = (
                "I18N_INCOMPLETE_ARABIC_PLURALS" if base_lang == "ar" else "I18N_INCOMPLETE_PLURALS"
            )
            if expected_plurals is not None:
                missing_labels = ", ".join(
                    f"[{idx}] ({expected_plurals[idx]})" for idx in missing_indices
                )
            else:
                missing_labels = ", ".join(f"[{idx}]" for idx in missing_indices)
            findings.append(
                LocaleFinding(
                    code=code,
                    severity="warning",
                    key=entry.key,
                    message=(
                        f"PO plural entry '{entry.key}' for '{base_lang}' is missing "
                        f"msgstr index/indices: {missing_labels}."
                    ),
                )
            )

        if expected_plurals is not None:
            unexpected_indices = [
                idx for idx in sorted(entry.msgstr_plural) if idx >= len(expected_plurals)
            ]
            if unexpected_indices:
                findings.append(
                    LocaleFinding(
                        code="I18N_UNEXPECTED_PLURAL_FORM",
                        severity="warning",
                        key=entry.key,
                        message=(
                            f"PO plural entry '{entry.key}' for '{base_lang}' includes "
                            f"unexpected msgstr indices {unexpected_indices}; expected "
                            f"{len(expected_plurals)} ({', '.join(expected_plurals)})."
                        ),
                    )
                )

        singular_ph = extract_placeholders(entry.msgid)
        plural_ph = extract_placeholders(entry.msgid_plural)
        allowed_ph = singular_ph | plural_ph

        for idx, text in sorted(entry.msgstr_plural.items()):
            branch_key = f"{entry.key}[{idx}]"
            _audit_target_string(
                branch_key,
                text,
                target_lang=lang,
                findings=findings,
                bundle_digit_styles=bundle_digit_styles,
            )
            if not text.strip():
                continue

            category = (
                expected_plurals[idx]
                if expected_plurals is not None and idx < len(expected_plurals)
                else None
            )
            required_ph = (
                set()
                if category in {"zero", "one", "two"} and expected_plurals != ("one",)
                else plural_ph
            )
            _check_placeholder_parity(
                branch_key,
                allowed_ph,
                extract_placeholders(text),
                findings,
                required_src_ph=required_ph,
            )

    if source is not None:
        target_keys = {entry.key for entry in target.entries}
        for src_entry in source.entries:
            if src_entry.key not in target_keys:
                findings.append(
                    LocaleFinding(
                        code="I18N_MISSING_KEY",
                        severity="error",
                        key=src_entry.key,
                        message=(
                            f"Translation key '{src_entry.key}' is missing from target PO catalog."
                        ),
                    )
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

    return findings


def audit_po_text(
    target_text: str,
    *,
    source_text: str | None = None,
    target_lang: str | None = None,
) -> list[LocaleFinding]:
    """Parse and audit raw gettext ``.po`` text (and optional source ``.po``/``.pot`` text)."""
    target_catalog = parse_po(target_text)
    source_catalog = parse_po(source_text) if source_text is not None else None
    return audit_po_catalog(target_catalog, source=source_catalog, target_lang=target_lang)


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
    tgt_flat: dict[str, str] = {}
    plural_leaves: dict[str, str] = {}
    plural_findings: list[LocaleFinding] = []
    base_lang = _normalize_lang_subtag(target_lang)
    _walk_target_bundle(
        target,
        base_lang=base_lang,
        expected=get_cldr_plural_forms(base_lang),
        prefix="",
        flat=tgt_flat,
        plural_leaves=plural_leaves,
        plural_findings=plural_findings,
    )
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

        if "{" in src_val or "%" in src_val or "{" in tgt_val or "%" in tgt_val:
            _check_placeholder_parity(
                key,
                extract_placeholders(src_val),
                extract_placeholders(tgt_val),
                findings,
            )

    # Also validate extra plural branch values (e.g. Arabic few/many/two/zero) not in source
    for key, tgt_val in plural_leaves.items():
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

    findings.extend(plural_findings)

    return findings
