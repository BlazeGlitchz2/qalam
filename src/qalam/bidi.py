"""BiDi safety checks, script profiling, and FSI/PDI isolation helpers."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

# Dangerous BiDi override/embedding characters (CVE-2021-42574 / Trojan Source family)
_DANGEROUS_BIDI: dict[str, str] = {
    "\u202a": "LRE (Left-to-Right Embedding)",
    "\u202b": "RLE (Right-to-Left Embedding)",
    "\u202d": "LRO (Left-to-Right Override)",
    "\u202e": "RLO (Right-to-Left Override)",
}

_ISOLATE_OPEN = frozenset({"\u2066", "\u2067", "\u2068"})  # LRI, RLI, FSI
_ISOLATE_CLOSE = "\u2069"  # PDI
_EMBED_OPEN = frozenset({"\u202a", "\u202b", "\u202d", "\u202e"})
_EMBED_CLOSE = "\u202c"  # PDF

_FSI = "\u2068"
_LRI = "\u2066"
_PDI = "\u2069"

# Common LTR tokens that frequently get scrambled inside RTL UI strings
_CLEAN_LTR_TOKEN_RE = re.compile(
    r"(?P<url>https?://[^\s<>\")\]\u2066-\u2069]+)"
    r"|(?P<email>[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})"
    r"|(?P<phone>\+\d[\d\-() ]{5,}\d)"
    r"|(?P<placeholder>\{\{[^{}]+\}\}|\{[A-Za-z_][A-Za-z0-9_.-]*\}|%\([A-Za-z0-9_]+\)[sdif]|%(?:\d+\$)?[sdif])"
)

# Unicode script code-point ranges covering MENA & Africa scripts
_SCRIPT_RANGES: tuple[tuple[str, tuple[tuple[int, int], ...]], ...] = (
    (
        "Arabic",
        (
            (0x0600, 0x06FF),
            (0x0750, 0x077F),
            (0x08A0, 0x08FF),
            (0xFB50, 0xFDFF),
            (0xFE70, 0xFEFF),
        ),
    ),
    ("Tifinagh", ((0x2D30, 0x2D7F),)),
    ("Ethiopic", ((0x1200, 0x137F), (0x1380, 0x139F), (0x2D80, 0x2DDF), (0xAB00, 0xAB2F))),
    ("NKo", ((0x07C0, 0x07FF),)),
    ("Coptic", ((0x2C80, 0x2CFF), (0x03E2, 0x03EF))),
    ("Syriac", ((0x0700, 0x074F),)),
    ("Hebrew", ((0x0590, 0x05FF), (0xFB1D, 0xFB4F))),
    ("Thaana", ((0x0780, 0x07BF),)),
    ("Latin", ((0x0041, 0x005A), (0x0061, 0x007A), (0x00C0, 0x024F), (0x1E00, 0x1EFF))),
)

_RTL_SCRIPTS = frozenset({"Arabic", "NKo", "Syriac", "Hebrew", "Thaana"})
_RTL_BIDI_CLASSES = frozenset({"R", "AL"})
_BIDI_CONTROL_RE = re.compile(r"[\u202a-\u202e\u2066-\u2069]")


def _build_alpha_script_map() -> dict[str, str]:
    mapping: dict[str, str] = {}
    for name, ranges in _SCRIPT_RANGES:
        for start, end in ranges:
            for cp in range(start, end + 1):
                ch = chr(cp)
                if ch.isalpha():
                    mapping.setdefault(ch, name)
    return mapping


_ALPHA_SCRIPT_MAP: dict[str, str] = _build_alpha_script_map()


@dataclass(frozen=True)
class BidiFinding:
    """Single bidirectional safety finding."""

    code: str
    severity: str
    message: str
    index: int
    snippet: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Serialize finding for JSON output."""
        return {
            "code": self.code,
            "severity": self.severity,
            "message": self.message,
            "index": self.index,
            "snippet": self.snippet,
        }


@dataclass(frozen=True)
class BidiReport:
    """Summary of script composition and BiDi safety checks for a string."""

    scripts: dict[str, int]
    contains_rtl: bool
    findings: tuple[BidiFinding, ...] = field(default_factory=tuple)

    @property
    def is_safe(self) -> bool:
        """Return True when no BiDi safety findings were reported."""
        return len(self.findings) == 0

    def to_dict(self) -> dict[str, Any]:
        """Serialize report for JSON output."""
        return {
            "scripts": self.scripts,
            "contains_rtl": self.contains_rtl,
            "is_safe": self.is_safe,
            "findings": [f.to_dict() for f in self.findings],
        }


def profile_scripts(text: str) -> dict[str, int]:
    """Count characters belonging to major MENA and African Unicode scripts."""
    if not text:
        return {}
    counts: dict[str, int] = {}
    get_script = _ALPHA_SCRIPT_MAP.get
    for ch, freq in Counter(text).items():
        script = get_script(ch)
        if script is not None:
            counts[script] = counts.get(script, 0) + freq
    return dict(sorted(counts.items(), key=lambda item: (-item[1], item[0])))


def has_rtl_characters(text: str) -> bool:
    """Return True if ``text`` contains strong RTL characters."""
    if not text or text.isascii():
        return False
    bidi = unicodedata.bidirectional
    if len(text) <= 24:
        return any(bidi(ch) in _RTL_BIDI_CLASSES for ch in text)
    if bidi(text[0]) in _RTL_BIDI_CLASSES:
        return True
    return any(bidi(ch) in _RTL_BIDI_CLASSES for ch in set(text))


def _is_inside_isolate(text: str, start: int, end: int) -> bool:
    """Check whether span ``[start, end)`` is directly wrapped inside an isolate pair."""
    if start > 0 and end < len(text):
        return text[start - 1] in _ISOLATE_OPEN and text[end] == _ISOLATE_CLOSE
    return False


def check_bidi_controls(text: str) -> tuple[BidiFinding, ...]:
    """Inspect ``text`` for dangerous BiDi overrides and unbalanced isolates/embeddings."""
    if not text or text.isascii():
        return ()

    findings: list[BidiFinding] = []
    isolate_depth = 0
    embed_depth = 0

    for match in _BIDI_CONTROL_RE.finditer(text):
        ch = match.group(0)
        idx = match.start()
        danger = _DANGEROUS_BIDI.get(ch)
        if danger is not None:
            findings.append(
                BidiFinding(
                    code="BIDI_OVERRIDE",
                    severity="error",
                    message=f"Dangerous bidirectional control character detected: {danger}",
                    index=idx,
                    snippet=f"U+{ord(ch):04X}",
                )
            )
        if ch in _ISOLATE_OPEN:
            isolate_depth += 1
        elif ch == _ISOLATE_CLOSE:
            if isolate_depth == 0:
                findings.append(
                    BidiFinding(
                        code="BIDI_UNMATCHED_PDI",
                        severity="warning",
                        message=(
                            "Unmatched Pop Directional Isolate (U+2069) "
                            "without matching LRI/RLI/FSI."
                        ),
                        index=idx,
                        snippet="U+2069",
                    )
                )
            else:
                isolate_depth -= 1
        elif ch in _EMBED_OPEN:
            embed_depth += 1
        elif ch == _EMBED_CLOSE:
            if embed_depth == 0:
                findings.append(
                    BidiFinding(
                        code="BIDI_UNMATCHED_PDF",
                        severity="warning",
                        message=(
                            "Unmatched Pop Directional Formatting (U+202C) "
                            "without matching embedding/override."
                        ),
                        index=idx,
                        snippet="U+202C",
                    )
                )
            else:
                embed_depth -= 1

    if isolate_depth > 0:
        findings.append(
            BidiFinding(
                code="BIDI_UNCLOSED_ISOLATE",
                severity="error",
                message=f"{isolate_depth} unclosed directional isolate(s) missing PDI (U+2069).",
                index=len(text),
            )
        )
    if embed_depth > 0:
        findings.append(
            BidiFinding(
                code="BIDI_UNCLOSED_EMBEDDING",
                severity="error",
                message=(
                    f"{embed_depth} unclosed directional embedding/override(s) "
                    "missing PDF (U+202C)."
                ),
                index=len(text),
            )
        )

    return tuple(findings)


def check_bidi_safety(text: str, *, check_unisolated_tokens: bool = True) -> BidiReport:
    """Inspect ``text`` for dangerous BiDi controls, imbalances, and unisolated LTR tokens."""
    scripts = profile_scripts(text)
    rtl_present = any(s in _RTL_SCRIPTS for s in scripts) or has_rtl_characters(text)
    findings = list(check_bidi_controls(text))

    if rtl_present and check_unisolated_tokens:
        for match in _CLEAN_LTR_TOKEN_RE.finditer(text):
            start, end = match.span()
            if _is_inside_isolate(text, start, end):
                continue
            token_kind = match.lastgroup or "token"
            findings.append(
                BidiFinding(
                    code="BIDI_UNISOLATED_LTR_TOKEN",
                    severity="warning",
                    message=(
                        f"Unisolated {token_kind} inside RTL text may reorder visually; "
                        "wrap with LRI/PDI (U+2066...U+2069) or FSI/PDI (U+2068...U+2069)."
                    ),
                    index=start,
                    snippet=match.group(0),
                )
            )

    return BidiReport(scripts=scripts, contains_rtl=rtl_present, findings=tuple(findings))


def isolate_ltr_tokens(text: str, *, use_fsi: bool = False) -> str:
    """Wrap unisolated LTR tokens (URLs, emails, phone numbers, placeholders) inside RTL text.

    Args:
        text: Input string.
        use_fsi: If True, wrap with First-Strong Isolate (U+2068...U+2069).
            Otherwise wrap with Left-to-Right Isolate (U+2066...U+2069).
    """
    if not has_rtl_characters(text):
        return text

    opener = _FSI if use_fsi else _LRI
    parts: list[str] = []
    last_end = 0

    for match in _CLEAN_LTR_TOKEN_RE.finditer(text):
        start, end = match.span()
        parts.append(text[last_end:start])
        token = match.group(0)
        if _is_inside_isolate(text, start, end):
            parts.append(token)
        else:
            parts.append(f"{opener}{token}{_PDI}")
        last_end = end

    parts.append(text[last_end:])
    return "".join(parts)
