"""Unicode normalization and digit conversion utilities for MENA & Africa text."""

from __future__ import annotations

import re
import unicodedata
from typing import Literal

DigitStyle = Literal["keep", "western", "eastern", "extended"]

# Arabic diacritics (harakat, tanwin, shadda, sukun, superscript alef, etc.)
_ARABIC_DIACRITICS_RE = re.compile(
    r"[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06DC\u06DF-\u06E4\u06E7\u06E8\u06EA-\u06ED]"
)

# Tatweel / Kashida (U+0640)
_TATWEEL = "\u0640"

# Zero-width & directional invisible control chars (excluding ZWNJ when preserved)
_BIDI_CONTROL_CHARS = frozenset(
    {
        "\u200e",  # LRM
        "\u200f",  # RLM
        "\u061c",  # ALM
        "\u202a",  # LRE
        "\u202b",  # RLE
        "\u202c",  # PDF
        "\u202d",  # LRO
        "\u202e",  # RLO
        "\u2066",  # LRI
        "\u2067",  # RLI
        "\u2068",  # FSI
        "\u2069",  # PDI
    }
)

_ALEF_MAP = str.maketrans(
    {
        "\u0622": "\u0627",  # آ -> ا
        "\u0623": "\u0627",  # أ -> ا
        "\u0625": "\u0627",  # إ -> ا
        "\u0671": "\u0627",  # ٱ -> ا
    }
)

_YEH_MAP = str.maketrans(
    {
        "\u0649": "\u064a",  # ى -> ي
        "\u06cc": "\u064a",  # ی (Farsi Yeh) -> ي
    }
)

_KAF_MAP = str.maketrans(
    {
        "\u06a9": "\u0643",  # ک (Keheh) -> ك
    }
)

_TA_MARBUTA_MAP = str.maketrans(
    {
        "\u0629": "\u0647",  # ة -> ه
    }
)

_WESTERN_DIGITS = "0123456789"
_EASTERN_ARABIC_DIGITS = "٠١٢٣٤٥٦٧٨٩"
_EXTENDED_ARABIC_DIGITS = "۰۱۲۳۴۵۶۷۸۹"

_WESTERN_DIGIT_RE = re.compile(r"[0-9]")
_EASTERN_DIGIT_RE = re.compile(r"[\u0660-\u0669]")
_EXTENDED_DIGIT_RE = re.compile(r"[\u06f0-\u06f9]")

_TO_WESTERN = str.maketrans(
    _EASTERN_ARABIC_DIGITS + _EXTENDED_ARABIC_DIGITS,
    _WESTERN_DIGITS + _WESTERN_DIGITS,
)
_TO_EASTERN = str.maketrans(
    _WESTERN_DIGITS + _EXTENDED_ARABIC_DIGITS,
    _EASTERN_ARABIC_DIGITS + _EASTERN_ARABIC_DIGITS,
)
_TO_EXTENDED = str.maketrans(
    _WESTERN_DIGITS + _EASTERN_ARABIC_DIGITS,
    _EXTENDED_ARABIC_DIGITS + _EXTENDED_ARABIC_DIGITS,
)


def strip_diacritics(text: str) -> str:
    """Remove Arabic combining marks (harakat, tanwin, shadda, sukun, Qur'anic marks)."""
    return _ARABIC_DIACRITICS_RE.sub("", text)


def strip_tatweel(text: str) -> str:
    """Remove Arabic tatweel/kashida elongation characters (U+0640)."""
    return text.replace(_TATWEEL, "")


def strip_bidi_controls(text: str) -> str:
    """Remove Unicode bidirectional formatting control characters."""
    return "".join(ch for ch in text if ch not in _BIDI_CONTROL_CHARS)


def convert_digits(text: str, style: DigitStyle = "western") -> str:
    """Convert decimal digits between Western, Eastern Arabic-Indic, and Extended Arabic-Indic.

    Args:
        text: Input string.
        style: Target digit system: ``"keep"``, ``"western"`` (0-9),
            ``"eastern"`` (٠-٩), or ``"extended"`` (۰-۹).

    Raises:
        ValueError: If ``style`` is not one of the supported values.
    """
    if style == "keep":
        return text
    if style == "western":
        return text.translate(_TO_WESTERN)
    if style == "eastern":
        return text.translate(_TO_EASTERN)
    if style == "extended":
        return text.translate(_TO_EXTENDED)
    raise ValueError(f"Unsupported digit style: {style!r}")


def update_digit_styles(text: str, styles: set[str]) -> None:
    """Update ``styles`` in place with any new decimal digit systems found in ``text``."""
    if not text or len(styles) == 3:
        return
    if "western" not in styles and _WESTERN_DIGIT_RE.search(text) is not None:
        styles.add("western")
    if text.isascii():
        return
    if "eastern" not in styles and _EASTERN_DIGIT_RE.search(text) is not None:
        styles.add("eastern")
    if "extended" not in styles and _EXTENDED_DIGIT_RE.search(text) is not None:
        styles.add("extended")


def detect_digit_styles(text: str) -> set[str]:
    """Return the set of decimal digit systems present in ``text``."""
    styles: set[str] = set()
    update_digit_styles(text, styles)
    return styles


def normalize_arabic(
    text: str,
    *,
    strip_harakat: bool = True,
    remove_tatweel: bool = True,
    unify_alef: bool = True,
    unify_yeh: bool = True,
    unify_kaf: bool = True,
    unify_ta_marbuta: bool = False,
    digits: DigitStyle = "keep",
    remove_bidi_controls: bool = False,
    collapse_whitespace: bool = False,
) -> str:
    """Normalize Arabic and MENA-script text for search, indexing, and QA comparisons.

    Note:
        ``unify_ta_marbuta`` defaults to ``False`` because folding ة -> ه changes
        orthography and is primarily useful for loose search indexing rather than UI text.
    """
    result = unicodedata.normalize("NFC", text)
    if remove_bidi_controls:
        result = strip_bidi_controls(result)
    if strip_harakat:
        result = strip_diacritics(result)
    if remove_tatweel:
        result = strip_tatweel(result)
    if unify_alef:
        result = result.translate(_ALEF_MAP)
    if unify_yeh:
        result = result.translate(_YEH_MAP)
    if unify_kaf:
        result = result.translate(_KAF_MAP)
    if unify_ta_marbuta:
        result = result.translate(_TA_MARBUTA_MAP)
    if digits != "keep":
        result = convert_digits(result, style=digits)
    if collapse_whitespace:
        result = re.sub(r"\s+", " ", result).strip()
    return result
