"""Command-line interface for qalam."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from .bidi import check_bidi_safety, isolate_ltr_tokens
from .calendars import CalendarName, convert_date
from .css_audit import MarkupFinding, audit_css, audit_html_markup
from .locale_audit import audit_locale_pair
from .normalize import DigitStyle, normalize_arabic

_CSS_EXTENSIONS = {".css", ".scss", ".sass", ".less"}
_HTML_EXTENSIONS = {".html", ".htm"}
_IGNORE_DIRS = {".git", "node_modules", ".venv", "venv", "dist", "build", "__pycache__"}


def _iter_files(target: Path, extensions: set[str]) -> list[Path]:
    if target.is_file():
        return [target]
    files: list[Path] = []
    for path in sorted(target.rglob("*")):
        if any(part in _IGNORE_DIRS for part in path.parts):
            continue
        if path.is_file() and path.suffix.lower() in extensions:
            files.append(path)
    return files


def _read_text_arg(value: str | None) -> str:
    if value is not None:
        return value
    return sys.stdin.read()


def _emit_json(payload: Any) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def _cmd_normalize(args: argparse.Namespace) -> int:
    text = _read_text_arg(args.text)
    digits: DigitStyle = args.digits
    result = normalize_arabic(
        text,
        strip_harakat=args.strip_diacritics,
        remove_tatweel=not args.keep_tatweel,
        unify_alef=not args.keep_alef,
        unify_yeh=not args.keep_yeh,
        unify_kaf=not args.keep_kaf,
        unify_ta_marbuta=args.unify_ta_marbuta,
        digits=digits,
        remove_bidi_controls=args.strip_bidi,
        collapse_whitespace=args.collapse_whitespace,
    )
    print(result)
    return 0


def _cmd_bidi_check(args: argparse.Namespace) -> int:
    text = _read_text_arg(args.text)
    report = check_bidi_safety(text, check_unisolated_tokens=not args.no_token_check)
    if args.json:
        _emit_json(report.to_dict())
    else:
        scripts = ", ".join(f"{name}={count}" for name, count in report.scripts.items()) or "none"
        print(f"scripts: {scripts}")
        print(f"contains_rtl: {report.contains_rtl}")
        if report.is_safe:
            print("status: OK")
        else:
            for finding in report.findings:
                extra = f" [{finding.snippet}]" if finding.snippet else ""
                print(
                    f"{finding.severity.upper()} {finding.code} "
                    f"@{finding.index}{extra}: {finding.message}"
                )
    return 0 if report.is_safe else 1


def _cmd_bidi_isolate(args: argparse.Namespace) -> int:
    text = _read_text_arg(args.text)
    print(isolate_ltr_tokens(text, use_fsi=args.fsi))
    return 0


def _collect_markup_findings(paths: list[Path]) -> list[MarkupFinding]:
    findings: list[MarkupFinding] = []
    for target in paths:
        for path in _iter_files(target, _CSS_EXTENSIONS | _HTML_EXTENSIONS):
            content = path.read_text(encoding="utf-8")
            rel = str(path)
            if path.suffix.lower() in _CSS_EXTENSIONS:
                findings.extend(audit_css(content, filename=rel))
            else:
                findings.extend(audit_html_markup(content, filename=rel))
    return findings


def _cmd_audit_css(args: argparse.Namespace) -> int:
    paths = [Path(p) for p in args.paths]
    for path in paths:
        if not path.exists():
            print(f"Error: path not found: {path}", file=sys.stderr)
            return 2

    findings = _collect_markup_findings(paths)
    if args.json:
        _emit_json([f.to_dict() for f in findings])
    else:
        if not findings:
            print("OK: no RTL CSS/HTML findings.")
        for f in findings:
            loc = f"{f.file}:{f.line}:{f.column}" if f.file else f"{f.line}:{f.column}"
            print(f"{f.severity.upper()} {loc} {f.code}: {f.message} -> {f.suggestion}")
    return 0 if not findings else 1


def _cmd_audit_i18n(args: argparse.Namespace) -> int:
    source_path = Path(args.source)
    target_path = Path(args.target)
    for path in (source_path, target_path):
        if not path.is_file():
            print(f"Error: file not found: {path}", file=sys.stderr)
            return 2

    try:
        source_data = json.loads(source_path.read_text(encoding="utf-8"))
        target_data = json.loads(target_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        print(f"Error: invalid JSON: {exc}", file=sys.stderr)
        return 2

    if not isinstance(source_data, dict) or not isinstance(target_data, dict):
        print("Error: locale files must contain top-level JSON objects.", file=sys.stderr)
        return 2

    findings = audit_locale_pair(source_data, target_data, target_lang=args.lang)
    if args.json:
        _emit_json([f.to_dict() for f in findings])
    else:
        if not findings:
            print("OK: localization bundle passed all checks.")
        for f in findings:
            print(f"{f.severity.upper()} [{f.key}] {f.code}: {f.message}")
    return 0 if not findings else 1


def _cmd_date(args: argparse.Namespace) -> int:
    source: CalendarName = args.source
    try:
        converted = convert_date(args.date, source=source)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    if args.json:
        _emit_json(
            {
                name: {
                    "date": cal.isoformat(),
                    "year": cal.year,
                    "month": cal.month,
                    "day": cal.day,
                    "month_name": cal.month_name,
                }
                for name, cal in converted.items()
            }
        )
    else:
        for name, cal in converted.items():
            print(f"{name + ':':11s} {cal.isoformat()} ({cal.month_name})")
    return 0


def _cmd_scan(args: argparse.Namespace) -> int:
    roots = [Path(p) for p in (args.paths or ["."])]
    for root in roots:
        if not root.exists():
            print(f"Error: path not found: {root}", file=sys.stderr)
            return 2

    markup_findings = _collect_markup_findings(roots)
    bidi_findings: list[dict[str, Any]] = []

    text_exts = _CSS_EXTENSIONS | _HTML_EXTENSIONS | {".json", ".md", ".txt", ".py", ".js", ".ts"}
    for root in roots:
        for path in _iter_files(root, text_exts):
            try:
                content = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            report = check_bidi_safety(content, check_unisolated_tokens=False)
            for finding in report.findings:
                entry = finding.to_dict()
                entry["file"] = str(path)
                bidi_findings.append(entry)

    total = len(markup_findings) + len(bidi_findings)
    if args.json:
        _emit_json(
            {
                "paths": [str(r) for r in roots],
                "total_findings": total,
                "markup_findings": [f.to_dict() for f in markup_findings],
                "bidi_findings": bidi_findings,
            }
        )
    else:
        target_label = ", ".join(str(r) for r in roots)
        if total == 0:
            print(f"OK: {target_label} passed all qalam checks.")
        else:
            for f in markup_findings:
                print(f"{f.severity.upper()} {f.file}:{f.line}:{f.column} {f.code}: {f.message}")
            for entry in bidi_findings:
                print(
                    f"{entry['severity'].upper()} {entry['file']}@{entry['index']} "
                    f"{entry['code']}: {entry['message']}"
                )
    return 0 if total == 0 else 1


def build_parser() -> argparse.ArgumentParser:
    """Build the top-level ``qalam`` CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="qalam",
        description=(
            "Zero-dependency RTL, BiDi, Arabic/African-script normalization, "
            "localization QA, and offline multi-calendar toolkit."
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_norm = sub.add_parser("normalize", help="Normalize Arabic/MENA text and digits.")
    p_norm.add_argument("text", nargs="?", help="Input text (reads stdin if omitted).")
    p_norm.add_argument(
        "--digits",
        choices=("keep", "western", "eastern", "extended"),
        default="keep",
        help="Target decimal digit system.",
    )
    p_norm.add_argument(
        "--strip-diacritics",
        action="store_true",
        help="Remove Arabic diacritics (harakat).",
    )
    p_norm.add_argument("--keep-tatweel", action="store_true", help="Keep tatweel (U+0640).")
    p_norm.add_argument("--keep-alef", action="store_true", help="Do not unify Alef variants.")
    p_norm.add_argument("--keep-yeh", action="store_true", help="Do not unify Yeh variants.")
    p_norm.add_argument("--keep-kaf", action="store_true", help="Do not unify Kaf variants.")
    p_norm.add_argument(
        "--unify-ta-marbuta",
        action="store_true",
        help="Fold Ta Marbuta (ة) to Heh (ه) for loose search indexing.",
    )
    p_norm.add_argument(
        "--strip-bidi",
        action="store_true",
        help="Remove invisible BiDi control characters.",
    )
    p_norm.add_argument(
        "--collapse-whitespace",
        action="store_true",
        help="Collapse repeated whitespace and strip edges.",
    )
    p_norm.set_defaults(func=_cmd_normalize)

    p_bidi = sub.add_parser("bidi-check", help="Check text for BiDi risks and profile scripts.")
    p_bidi.add_argument("text", nargs="?", help="Input text (reads stdin if omitted).")
    p_bidi.add_argument(
        "--no-token-check",
        action="store_true",
        help="Skip unisolated LTR token warnings.",
    )
    p_bidi.add_argument("--json", action="store_true", help="Emit JSON output.")
    p_bidi.set_defaults(func=_cmd_bidi_check)

    p_iso = sub.add_parser(
        "bidi-isolate",
        help="Wrap unisolated LTR tokens in RTL text with LRI/PDI (or FSI/PDI).",
    )
    p_iso.add_argument("text", nargs="?", help="Input text (reads stdin if omitted).")
    p_iso.add_argument(
        "--fsi",
        action="store_true",
        help="Use First-Strong Isolate (U+2068) instead of LRI (U+2066).",
    )
    p_iso.set_defaults(func=_cmd_bidi_isolate)

    p_css = sub.add_parser("audit-css", help="Audit CSS/SCSS and HTML files for RTL readiness.")
    p_css.add_argument("paths", nargs="+", help="Files or directories to scan.")
    p_css.add_argument("--json", action="store_true", help="Emit JSON output.")
    p_css.set_defaults(func=_cmd_audit_css)

    p_i18n = sub.add_parser(
        "audit-i18n",
        help="Audit a target JSON localization bundle against a source locale.",
    )
    p_i18n.add_argument("--source", required=True, help="Source JSON locale file (e.g. en.json).")
    p_i18n.add_argument("--target", required=True, help="Target JSON locale file (e.g. ar.json).")
    p_i18n.add_argument("--lang", default="ar", help="Target BCP 47 language code (default: ar).")
    p_i18n.add_argument("--json", action="store_true", help="Emit JSON output.")
    p_i18n.set_defaults(func=_cmd_audit_i18n)

    p_date = sub.add_parser(
        "date",
        help="Convert YYYY-MM-DD across Gregorian, Islamic (Hijri), and Ethiopian calendars.",
    )
    p_date.add_argument(
        "--from",
        dest="source",
        choices=("gregorian", "hijri", "ethiopian"),
        default="gregorian",
        help="Source calendar system.",
    )
    p_date.add_argument("date", help="Date formatted as YYYY-MM-DD.")
    p_date.add_argument("--json", action="store_true", help="Emit JSON output.")
    p_date.set_defaults(func=_cmd_date)

    p_scan = sub.add_parser("scan", help="Scan files or directories for RTL markup and BiDi risks.")
    p_scan.add_argument(
        "paths",
        nargs="*",
        help="Directories or files to scan (defaults to '.').",
    )
    p_scan.add_argument("--json", action="store_true", help="Emit JSON output.")
    p_scan.set_defaults(func=_cmd_scan)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point returning an integer exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)
    handler = args.func
    return int(handler(args))


if __name__ == "__main__":
    raise SystemExit(main())
