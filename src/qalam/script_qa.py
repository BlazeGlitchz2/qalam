"""Script-specific quality assurance rules for Ethiopian (Ethiopic/Ge'ez) and Amazigh (Tifinagh)."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

_MASK_NON_PROSE_RE = re.compile(
    r"https?://[^\s<>\")\]\u2066-\u2069]+"
    r"|[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"
    r"|\{\{[^{}]+\}\}"
    r"|\{[A-Za-z_][A-Za-z0-9_.-]*\}"
    r"|%\([A-Za-z0-9_]+\)[sdif]"
    r"|%(?:\d+\$)?[sdif]"
)

_TOKEN_SPLIT_RE = re.compile(r"[^\s/\-—–:]+")

_RTL_DIRECTIONAL_MARKS: dict[str, str] = {
    "\u200f": "RLM (Right-to-Left Mark)",
    "\u061c": "ALM (Arabic Letter Mark)",
    "\u202b": "RLE (Right-to-Left Embedding)",
    "\u202e": "RLO (Right-to-Left Override)",
    "\u2067": "RLI (Right-to-Left Isolate)",
}

# Ethiopic constants
_ETHIOPIC_COMBINING_MARKS = frozenset({"\u135d", "\u135e", "\u135f"})
_ETHIOPIC_CLAUSE_PUNCT = frozenset(
    {"\u1362", "\u1363", "\u1364", "\u1365", "\u1366", "\u1367", "\u1368"}
)
_ETHIOPIC_SENTENCE_PUNCT = frozenset({"\u1362", "\u1363", "\u1364"})  # ። ፣ ፤
_ETHIOPIC_LANGS = frozenset({"am", "ti", "gez"})

# Tifinagh constants
_TIFINAGH_LABIALIZATION = "\u2d6f"  # ⵯ
_TIFINAGH_JOINER = "\u2d7f"  # ⵿
_TIFINAGH_LANGS = frozenset({"zgh", "tzm", "ber"})
_TIFINAGH_PRIMARY_LANGS = frozenset({"zgh"})

_ASCII_DECIMAL_RE = re.compile(r"(?<=\d)[.,](?=\d)")
_ELLIPSIS_RE = re.compile(r"\.{2,}")

# C-speed prefilter & targeted match regexes
_ETHIOPIC_BLOCK_RE = re.compile(r"[\u1200-\u139f\u2d80-\u2ddf\uab00-\uab2f]")
_ETHIOPIC_LETTER_RE = re.compile(r"[\u1200-\u135a\u1380-\u138f\u2d80-\u2ddf\uab00-\uab2f]")
_ETHIOPIC_MARK_OR_PUNCT_RE = re.compile(r"[\u135d-\u135f\u1362-\u1368]")
_ETHIOPIC_NUMERAL_RE = re.compile(r"[\u1369-\u137c]")

_TIFINAGH_BLOCK_RE = re.compile(r"[\u2d30-\u2d7f]")
_TIFINAGH_LETTER_RE = re.compile(r"[\u2d30-\u2d67]")
_TIFINAGH_SPECIAL_RE = re.compile(r"[\u2d68-\u2d6f\u2d71-\u2d7f]")

_ASCII_DIGIT_RE = re.compile(r"[0-9]")
_RTL_MARK_RE = re.compile(r"[\u200f\u061c\u202b\u202e\u2067]")
_FOREIGN_LETTER_RE = re.compile(
    r"[A-Za-z\u00c0-\u024f\u1e00-\u1eff\u0400-\u04ff\u0600-\u06ff\u0750-\u077f\u08a0-\u08ff]"
)
_LOWERCASE_LATIN_RE = re.compile(r"[a-z\u00df-\u00f6\u00f8-\u00ff\u0100-\u024f\u1e00-\u1eff]")


@dataclass(frozen=True)
class ScriptFinding:
    """Single script-specific localization or text QA finding."""

    code: str
    severity: str
    script: str
    index: int
    message: str
    snippet: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Serialize finding for JSON output."""
        return {
            "code": self.code,
            "severity": self.severity,
            "script": self.script,
            "index": self.index,
            "message": self.message,
            "snippet": self.snippet,
        }


def _normalize_lang(lang: str) -> str:
    return lang.strip().lower().replace("_", "-").split("-", 1)[0]


def _mask_non_prose(text: str) -> str:
    """Replace URLs, emails, and format placeholders with spaces to preserve indices."""
    if "{" not in text and "%" not in text and "@" not in text and "http" not in text:
        return text
    return _MASK_NON_PROSE_RE.sub(lambda m: " " * len(m.group(0)), text)


def _is_ethiopic_letter(ch: str) -> bool:
    cp = ord(ch)
    return (
        (0x1200 <= cp <= 0x135A)
        or (0x1380 <= cp <= 0x138F)
        or (0x2D80 <= cp <= 0x2DDF)
        or (0xAB00 <= cp <= 0xAB2F)
    )


def _is_ethiopic_numeral(ch: str) -> bool:
    return 0x1369 <= ord(ch) <= 0x137C


def _is_tifinagh_letter(ch: str) -> bool:
    return 0x2D30 <= ord(ch) <= 0x2D67


def _is_tifinagh_unassigned(cp: int) -> bool:
    return (0x2D68 <= cp <= 0x2D6E) or (0x2D71 <= cp <= 0x2D7E)


def _is_latin_letter(ch: str) -> bool:
    cp = ord(ch)
    return (
        (0x0041 <= cp <= 0x005A)
        or (0x0061 <= cp <= 0x007A)
        or (0x00C0 <= cp <= 0x024F)
        or (0x1E00 <= cp <= 0x1EFF)
    )


def _is_cyrillic_or_arabic_letter(ch: str) -> bool:
    cp = ord(ch)
    return (
        (0x0400 <= cp <= 0x04FF)
        or (0x0600 <= cp <= 0x06FF)
        or (0x0750 <= cp <= 0x077F)
        or (0x08A0 <= cp <= 0x08FF)
    )


def _has_rtl_script_chars(text: str) -> bool:
    return any(
        unicodedata.bidirectional(ch) in {"R", "AL"} and ch not in _RTL_DIRECTIONAL_MARKS
        for ch in text
    )


def _check_rtl_marks_on_ltr_script(
    text: str,
    *,
    script_name: str,
    code: str,
) -> list[ScriptFinding]:
    if _RTL_MARK_RE.search(text) is None:
        return []
    if _has_rtl_script_chars(text):
        return []
    findings: list[ScriptFinding] = []
    for match in _RTL_MARK_RE.finditer(text):
        ch = match.group(0)
        findings.append(
            ScriptFinding(
                code=code,
                severity="warning",
                script=script_name,
                index=match.start(),
                message=(
                    f"Stray RTL directional mark {_RTL_DIRECTIONAL_MARKS[ch]} "
                    f"inside LTR {script_name} text."
                ),
                snippet=f"U+{ord(ch):04X}",
            )
        )
    return findings


def _check_mixed_script_tokens(
    masked: str,
    *,
    script_name: str,
    is_target_char: Callable[[str], bool],
) -> list[ScriptFinding]:
    if _FOREIGN_LETTER_RE.search(masked) is None:
        return []
    findings: list[ScriptFinding] = []
    for match in _TOKEN_SPLIT_RE.finditer(masked):
        token = match.group(0)
        has_target = False
        has_foreign = False
        for ch in token:
            if is_target_char(ch):
                has_target = True
            elif _is_latin_letter(ch) or _is_cyrillic_or_arabic_letter(ch):
                has_foreign = True
            if has_target and has_foreign:
                findings.append(
                    ScriptFinding(
                        code="MIXED_SCRIPT_TOKEN",
                        severity="error",
                        script=script_name,
                        index=match.start(),
                        message=(
                            f"Token '{token}' mixes {script_name} and non-{script_name} "
                            "letters (possible keyboard layout or OCR corruption)."
                        ),
                        snippet=token,
                    )
                )
                break
    return findings


def _has_lowercase_latin(masked: str) -> bool:
    if _LOWERCASE_LATIN_RE.search(masked) is None:
        return False
    return any(_is_latin_letter(ch) and ch.islower() for ch in masked)


def audit_ethiopic_text(text: str, *, lang: str = "") -> list[ScriptFinding]:
    """Audit Ethiopic (Amharic/Tigrinya/Ge'ez) text for script and punctuation QA issues."""
    base_lang = _normalize_lang(lang)
    is_ethiopic_lang = base_lang in _ETHIOPIC_LANGS
    if not text:
        return []
    if text.isascii():
        if not is_ethiopic_lang:
            return []
        masked = _mask_non_prose(text)
        if _has_lowercase_latin(masked):
            return [
                ScriptFinding(
                    code="EXPECTED_ETHIOPIC_SCRIPT",
                    severity="warning",
                    script="Ethiopic",
                    index=0,
                    message=f"Expected Ethiopic script for '{base_lang}', found only Latin prose.",
                )
            ]
        return []

    has_ethiopic_block = _ETHIOPIC_BLOCK_RE.search(text) is not None
    if not has_ethiopic_block and not is_ethiopic_lang:
        return []

    masked = _mask_non_prose(text)
    has_ethiopic_letters = has_ethiopic_block and _ETHIOPIC_LETTER_RE.search(text) is not None
    findings: list[ScriptFinding] = []

    if is_ethiopic_lang and not has_ethiopic_letters and _has_lowercase_latin(masked):
        findings.append(
            ScriptFinding(
                code="EXPECTED_ETHIOPIC_SCRIPT",
                severity="warning",
                script="Ethiopic",
                index=0,
                message=(f"Expected Ethiopic script for '{base_lang}', found only Latin prose."),
            )
        )
        return findings

    if not has_ethiopic_block:
        return []

    # 1 & 2. Orphan combining marks (U+135D..U+135F) and punctuation spacing (U+1362..U+1368)
    text_len = len(text)
    for match in _ETHIOPIC_MARK_OR_PUNCT_RE.finditer(text):
        idx = match.start()
        ch = match.group(0)
        if ch in _ETHIOPIC_COMBINING_MARKS:
            if idx == 0 or not _is_ethiopic_letter(text[idx - 1]):
                findings.append(
                    ScriptFinding(
                        code="ETHIOPIC_ORPHAN_COMBINING_MARK",
                        severity="error",
                        script="Ethiopic",
                        index=idx,
                        message="Ethiopic combining mark must follow an Ethiopic base character.",
                        snippet=f"U+{ord(ch):04X}",
                    )
                )
        else:
            if idx > 0 and text[idx - 1] in (" ", "\t"):
                findings.append(
                    ScriptFinding(
                        code="ETHIOPIC_PUNCTUATION_SPACING",
                        severity="warning",
                        script="Ethiopic",
                        index=idx,
                        message=f"Unexpected whitespace before Ethiopic punctuation '{ch}'.",
                        snippet=ch,
                    )
                )
            if idx + 1 < text_len:
                nxt = text[idx + 1]
                if _is_ethiopic_letter(nxt) or _is_latin_letter(nxt):
                    findings.append(
                        ScriptFinding(
                            code="ETHIOPIC_PUNCTUATION_SPACING",
                            severity="warning",
                            script="Ethiopic",
                            index=idx,
                            message=f"Missing space after Ethiopic punctuation '{ch}'.",
                            snippet=text[max(0, idx - 2) : min(text_len, idx + 3)],
                        )
                    )

    # 3. Mixed Ethiopic and ASCII sentence/clause punctuation
    if has_ethiopic_letters and ("\u1362" in masked or "\u1363" in masked or "\u1364" in masked):
        punct_view = _ELLIPSIS_RE.sub("   ", _ASCII_DECIMAL_RE.sub(" ", masked))
        ascii_punct_idx = next(
            (i for i, ch in enumerate(punct_view) if ch in (".", ",", ";")),
            None,
        )
        if ascii_punct_idx is not None:
            findings.append(
                ScriptFinding(
                    code="ETHIOPIC_MIXED_PUNCTUATION",
                    severity="warning",
                    script="Ethiopic",
                    index=ascii_punct_idx,
                    message=(
                        "Text mixes Ethiopic punctuation (።/፣/፤) with ASCII punctuation (./,/;)."
                    ),
                    snippet=punct_view[ascii_punct_idx],
                )
            )

    # 4. Mixed Ge'ez numerals and Western digits
    if (
        _ETHIOPIC_NUMERAL_RE.search(masked) is not None
        and _ASCII_DIGIT_RE.search(masked) is not None
    ):
        findings.append(
            ScriptFinding(
                code="ETHIOPIC_MIXED_NUMERALS",
                severity="warning",
                script="Ethiopic",
                index=0,
                message="Text mixes Ethiopic Ge'ez numerals (፩-፼) with Western digits (0-9).",
            )
        )

    # 5. Stray RTL directional marks on LTR Ethiopic text
    if has_ethiopic_letters:
        findings.extend(
            _check_rtl_marks_on_ltr_script(
                text,
                script_name="Ethiopic",
                code="ETHIOPIC_SCRIPT_DIRECTION_MISMATCH",
            )
        )

    # 6. Mixed-script intra-word corruption
    findings.extend(
        _check_mixed_script_tokens(
            masked,
            script_name="Ethiopic",
            is_target_char=_is_ethiopic_letter,
        )
    )

    return findings


def audit_tifinagh_text(text: str, *, lang: str = "") -> list[ScriptFinding]:
    """Audit Amazigh (Tifinagh) text for modifier/joiner placement, direction, and script QA."""
    base_lang = _normalize_lang(lang)
    is_tifinagh_primary = base_lang in _TIFINAGH_PRIMARY_LANGS
    if not text:
        return []
    if text.isascii():
        if not is_tifinagh_primary:
            return []
        masked = _mask_non_prose(text)
        if _has_lowercase_latin(masked):
            return [
                ScriptFinding(
                    code="EXPECTED_TIFINAGH_SCRIPT",
                    severity="warning",
                    script="Tifinagh",
                    index=0,
                    message=f"Expected Tifinagh script for '{base_lang}', found only Latin prose.",
                )
            ]
        return []

    has_tifinagh_block = _TIFINAGH_BLOCK_RE.search(text) is not None
    if not has_tifinagh_block and base_lang not in _TIFINAGH_LANGS:
        return []

    masked = _mask_non_prose(text)
    has_tifinagh_letters = has_tifinagh_block and _TIFINAGH_LETTER_RE.search(text) is not None
    findings: list[ScriptFinding] = []

    if is_tifinagh_primary and not has_tifinagh_letters and _has_lowercase_latin(masked):
        findings.append(
            ScriptFinding(
                code="EXPECTED_TIFINAGH_SCRIPT",
                severity="warning",
                script="Tifinagh",
                index=0,
                message=(f"Expected Tifinagh script for '{base_lang}', found only Latin prose."),
            )
        )
        return findings

    if not has_tifinagh_block:
        return []

    text_len = len(text)
    for match in _TIFINAGH_SPECIAL_RE.finditer(text):
        idx = match.start()
        ch = match.group(0)
        cp = ord(ch)
        if ch == _TIFINAGH_LABIALIZATION:
            if idx == 0 or not _is_tifinagh_letter(text[idx - 1]):
                findings.append(
                    ScriptFinding(
                        code="TIFINAGH_DANGLING_LABIALIZATION",
                        severity="error",
                        script="Tifinagh",
                        index=idx,
                        message=(
                            "Tifinagh labialization mark 'ⵯ' (U+2D6F) must immediately "
                            "follow a Tifinagh consonant."
                        ),
                        snippet=ch,
                    )
                )
        elif ch == _TIFINAGH_JOINER:
            prev_ok = idx > 0 and _is_tifinagh_letter(text[idx - 1])
            next_ok = idx + 1 < text_len and _is_tifinagh_letter(text[idx + 1])
            if not (prev_ok and next_ok):
                findings.append(
                    ScriptFinding(
                        code="TIFINAGH_INVALID_JOINER",
                        severity="error",
                        script="Tifinagh",
                        index=idx,
                        message=(
                            "Tifinagh consonant joiner (U+2D7F) must appear strictly "
                            "between two Tifinagh letters."
                        ),
                        snippet="U+2D7F",
                    )
                )
        elif _is_tifinagh_unassigned(cp):
            findings.append(
                ScriptFinding(
                    code="TIFINAGH_UNASSIGNED_CODEPOINT",
                    severity="error",
                    script="Tifinagh",
                    index=idx,
                    message=(
                        f"Unassigned Unicode Tifinagh code point U+{cp:04X} detected "
                        "(possible legacy font encoding)."
                    ),
                    snippet=f"U+{cp:04X}",
                )
            )

    if has_tifinagh_letters:
        findings.extend(
            _check_rtl_marks_on_ltr_script(
                text,
                script_name="Tifinagh",
                code="TIFINAGH_SCRIPT_DIRECTION_MISMATCH",
            )
        )

    findings.extend(
        _check_mixed_script_tokens(
            masked,
            script_name="Tifinagh",
            is_target_char=lambda c: _is_tifinagh_letter(c) or c == _TIFINAGH_LABIALIZATION,
        )
    )

    return findings


def audit_script_qa(text: str, *, lang: str = "") -> list[ScriptFinding]:
    """Run script-specific QA rules (Ethiopic and Tifinagh) on ``text``."""
    if not text:
        return []
    findings: list[ScriptFinding] = []
    eth = audit_ethiopic_text(text, lang=lang)
    tif = audit_tifinagh_text(text, lang=lang)
    if not eth:
        return tif
    if not tif:
        return eth
    findings.extend(eth)
    findings.extend(tif)
    # Keep deterministic source order
    findings.sort(key=lambda f: (f.index, f.code))
    return findings


__all__ = [
    "ScriptFinding",
    "audit_ethiopic_text",
    "audit_script_qa",
    "audit_tifinagh_text",
]
