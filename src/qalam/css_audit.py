"""Static RTL readiness auditor for CSS/SCSS stylesheets and HTML markup."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

# Physical CSS properties mapped to CSS Logical Property equivalents
_PHYSICAL_PROPERTY_MAP: dict[str, str] = {
    "margin-left": "margin-inline-start",
    "margin-right": "margin-inline-end",
    "padding-left": "padding-inline-start",
    "padding-right": "padding-inline-end",
    "border-left": "border-inline-start",
    "border-right": "border-inline-end",
    "border-left-width": "border-inline-start-width",
    "border-right-width": "border-inline-end-width",
    "border-left-style": "border-inline-start-style",
    "border-right-style": "border-inline-end-style",
    "border-left-color": "border-inline-start-color",
    "border-right-color": "border-inline-end-color",
    "border-top-left-radius": "border-start-start-radius",
    "border-top-right-radius": "border-start-end-radius",
    "border-bottom-left-radius": "border-end-start-radius",
    "border-bottom-right-radius": "border-end-end-radius",
    "left": "inset-inline-start",
    "right": "inset-inline-end",
    "scroll-margin-left": "scroll-margin-inline-start",
    "scroll-margin-right": "scroll-margin-inline-end",
    "scroll-padding-left": "scroll-padding-inline-start",
    "scroll-padding-right": "scroll-padding-inline-end",
}

_PHYSICAL_VALUE_SUGGESTIONS: dict[tuple[str, str], str] = {
    ("text-align", "left"): "text-align: start",
    ("text-align", "right"): "text-align: end",
    ("float", "left"): "float: inline-start",
    ("float", "right"): "float: inline-end",
    ("clear", "left"): "clear: inline-start",
    ("clear", "right"): "clear: inline-end",
}

_CSS_DECL_RE = re.compile(r"(?<![A-Za-z0-9_-])([a-z-]+)\s*:\s*([^;{}\n]+)")
_CSS_COMMENT_RE = re.compile(r"/\*.*?\*/", re.DOTALL)
_HTML_TAG_RE = re.compile(r"<html\b([^>]*)>", re.IGNORECASE | re.DOTALL)
_ATTR_DIR_RE = re.compile(r"""\bdir\s*=\s*["']?([a-zA-Z]+)["']?""", re.IGNORECASE)
_ATTR_LANG_RE = re.compile(r"""\blang\s*=\s*["']?([a-zA-Z-]+)["']?""", re.IGNORECASE)

_RTL_LANG_PREFIXES = ("ar", "fa", "ur", "he", "ckb", "ps", "sd", "ug", "yi", "dv", "nqo", "syr")


@dataclass(frozen=True)
class MarkupFinding:
    """Single RTL CSS or HTML finding."""

    code: str
    severity: str
    line: int
    column: int
    message: str
    suggestion: str
    file: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Serialize finding for JSON output."""
        data: dict[str, Any] = {
            "code": self.code,
            "severity": self.severity,
            "line": self.line,
            "column": self.column,
            "message": self.message,
            "suggestion": self.suggestion,
        }
        if self.file:
            data["file"] = self.file
        return data


def _strip_comments_preserving_lines(css: str) -> str:
    if "/*" not in css:
        return css

    def _replace(match: re.Match[str]) -> str:
        return "".join(ch if ch in ("\n", "\r") else " " for ch in match.group(0))

    return _CSS_COMMENT_RE.sub(_replace, css)


_IMPORTANT_RE = re.compile(r"\s*!important\s*$", re.IGNORECASE)
_PHYSICAL_KEYWORD_RE = re.compile(r"^(\s*)(?:left|right)\b", re.IGNORECASE)


def audit_css(css: str, *, filename: str = "") -> list[MarkupFinding]:
    """Audit CSS/SCSS text for physical directional declarations that break RTL mirroring."""
    cleaned = _strip_comments_preserving_lines(css)
    findings: list[MarkupFinding] = []

    for line_no, line in enumerate(cleaned.splitlines(), start=1):
        if ":" not in line:
            continue
        for match in _CSS_DECL_RE.finditer(line):
            prop = match.group(1).lower()
            value = _IMPORTANT_RE.sub("", match.group(2).strip()).strip().lower()
            col = match.start(1) + 1

            if prop in _PHYSICAL_PROPERTY_MAP:
                logical = _PHYSICAL_PROPERTY_MAP[prop]
                findings.append(
                    MarkupFinding(
                        code="RTL_PHYSICAL_PROPERTY",
                        severity="warning",
                        line=line_no,
                        column=col,
                        message=(
                            f"Physical CSS property '{prop}' does not automatically "
                            "mirror in RTL layouts."
                        ),
                        suggestion=f"Replace '{prop}' with '{logical}'.",
                        file=filename,
                    )
                )
            elif (prop, value) in _PHYSICAL_VALUE_SUGGESTIONS:
                suggestion_decl = _PHYSICAL_VALUE_SUGGESTIONS[(prop, value)]
                findings.append(
                    MarkupFinding(
                        code="RTL_PHYSICAL_VALUE",
                        severity="warning",
                        line=line_no,
                        column=col,
                        message=(
                            f"Physical CSS declaration '{prop}: {value}' does not "
                            "mirror in RTL layouts."
                        ),
                        suggestion=f"Replace with '{suggestion_decl}'.",
                        file=filename,
                    )
                )

    return findings


def audit_html_markup(html: str, *, filename: str = "") -> list[MarkupFinding]:
    """Check HTML ``<html>`` root attributes for ``lang`` and RTL ``dir`` consistency."""
    findings: list[MarkupFinding] = []
    match = _HTML_TAG_RE.search(html)
    if match is None:
        return findings

    attrs = match.group(1)
    line_no = html.count("\n", 0, match.start()) + 1
    col = match.start() - html.rfind("\n", 0, match.start())

    lang_match = _ATTR_LANG_RE.search(attrs)
    dir_match = _ATTR_DIR_RE.search(attrs)

    if lang_match is None:
        findings.append(
            MarkupFinding(
                code="HTML_MISSING_LANG",
                severity="warning",
                line=line_no,
                column=col,
                message=(
                    "Root <html> element is missing a 'lang' attribute "
                    "(hurts screen readers & shaping)."
                ),
                suggestion='Add lang="ar" (or appropriate BCP 47 tag) to <html>.',
                file=filename,
            )
        )
        return findings

    lang = lang_match.group(1).lower()
    primary_lang = lang.split("-", 1)[0]
    is_rtl_lang = primary_lang in _RTL_LANG_PREFIXES

    if dir_match is None:
        if is_rtl_lang:
            findings.append(
                MarkupFinding(
                    code="HTML_MISSING_RTL_DIR",
                    severity="error",
                    line=line_no,
                    column=col,
                    message=(
                        f"Root <html> declares RTL language '{lang}' but is missing dir=\"rtl\"."
                    ),
                    suggestion='Add dir="rtl" to the <html> element.',
                    file=filename,
                )
            )
    else:
        direction = dir_match.group(1).lower()
        if is_rtl_lang and direction != "rtl":
            findings.append(
                MarkupFinding(
                    code="HTML_MISMATCHED_DIR",
                    severity="error",
                    line=line_no,
                    column=col,
                    message=(
                        f"Root <html> declares RTL language '{lang}' with dir=\"{direction}\"."
                    ),
                    suggestion='Change dir attribute to dir="rtl".',
                    file=filename,
                )
            )

    return findings


def fix_css(css: str) -> tuple[str, int]:
    """Rewrite physical CSS properties and directional values to logical equivalents.

    Comments, indentation, line endings, and ``!important`` modifiers are preserved.
    Returns ``(updated_css, fix_count)``.
    """
    cleaned = _strip_comments_preserving_lines(css)
    parts: list[str] = []
    last_end = 0
    fix_count = 0

    for match in _CSS_DECL_RE.finditer(cleaned):
        prop = match.group(1).lower()
        value = _IMPORTANT_RE.sub("", match.group(2).strip()).strip().lower()

        if prop in _PHYSICAL_PROPERTY_MAP:
            logical = _PHYSICAL_PROPERTY_MAP[prop]
            prop_start, prop_end = match.span(1)
            parts.append(css[last_end:prop_start])
            parts.append(logical)
            last_end = prop_end
            fix_count += 1
        elif (prop, value) in _PHYSICAL_VALUE_SUGGESTIONS:
            replacement_val = _PHYSICAL_VALUE_SUGGESTIONS[(prop, value)].split(":", 1)[1].strip()
            val_start, val_end = match.span(2)
            orig_val = css[val_start:val_end]
            updated_val, count = _PHYSICAL_KEYWORD_RE.subn(
                rf"\1{replacement_val}",
                orig_val,
                count=1,
            )
            if count > 0:
                parts.append(css[last_end:val_start])
                parts.append(updated_val)
                last_end = val_end
                fix_count += 1

    if fix_count == 0:
        return css, 0
    parts.append(css[last_end:])
    return "".join(parts), fix_count


def fix_html_markup(html: str) -> tuple[str, int]:
    """Add or correct ``dir="rtl"`` on ``<html>`` elements that declare an RTL language.

    Elements missing ``lang`` are left unchanged because the language cannot be inferred.
    Returns ``(updated_html, fix_count)``.
    """
    match = _HTML_TAG_RE.search(html)
    if match is None:
        return html, 0

    attrs = match.group(1)
    lang_match = _ATTR_LANG_RE.search(attrs)
    if lang_match is None:
        return html, 0

    primary_lang = lang_match.group(1).lower().split("-", 1)[0]
    if primary_lang not in _RTL_LANG_PREFIXES:
        return html, 0

    dir_match = _ATTR_DIR_RE.search(attrs)
    attrs_start, attrs_end = match.span(1)

    if dir_match is None:
        stripped = attrs.rstrip()
        trailing = attrs[len(stripped) :]
        new_attrs = f'{stripped} dir="rtl"{trailing}'
        return html[:attrs_start] + new_attrs + html[attrs_end:], 1

    if dir_match.group(1).lower() != "rtl":
        dir_start, dir_end = dir_match.span(1)
        new_attrs = attrs[:dir_start] + "rtl" + attrs[dir_end:]
        return html[:attrs_start] + new_attrs + html[attrs_end:], 1

    return html, 0
