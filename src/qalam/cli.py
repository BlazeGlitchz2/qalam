"""Command-line interface for qalam."""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import stat
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from .bidi import check_bidi_controls, check_bidi_safety, isolate_ltr_tokens
from .calendars import CalendarName, convert_date
from .css_audit import (
    MarkupFinding,
    audit_css,
    audit_html_markup,
    fix_css,
    fix_html_markup,
)
from .locale_audit import audit_locale_pair, audit_po_catalog, parse_po
from .normalize import DigitStyle, normalize_arabic
from .script_qa import audit_script_qa

_CSS_EXTENSIONS = {".css", ".scss", ".sass", ".less"}
_HTML_EXTENSIONS = {".html", ".htm"}
_PO_EXTENSIONS = {".po", ".pot"}
_IGNORE_DIRS = {".git", "node_modules", ".venv", "venv", "dist", "build", "__pycache__"}


class _CliInputError(Exception):
    """Raised when CLI input cannot be read or decoded."""


def _error(message: str) -> int:
    print(f"Error: {message}", file=sys.stderr)
    return 2


def _read_utf8_file(path: Path) -> str:
    with path.open("r", encoding="utf-8", newline="") as fh:
        return fh.read()


def atomic_write_text(path: Path, content: str, *, encoding: str = "utf-8") -> None:
    """Atomically write ``content`` to ``path`` via a same-directory temporary file."""
    parent = path.parent
    mode: int | None = None
    if path.exists():
        mode = stat.S_IMODE(path.stat().st_mode)

    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding=encoding,
            newline="",
            dir=parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as tmp:
            tmp_path = Path(tmp.name)
            tmp.write(content)
            tmp.flush()
            with contextlib.suppress(OSError):
                os.fsync(tmp.fileno())
        if mode is not None:
            os.chmod(tmp_path, mode)
        os.replace(tmp_path, path)
        tmp_path = None
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)


def _iter_files(target: Path, extensions: set[str]) -> list[Path]:
    if target.is_file():
        return [target]
    if not target.is_dir():
        raise OSError(f"unsupported file type: {target}")

    def _raise_walk_error(err: OSError) -> None:
        raise err

    files: list[Path] = []
    for root, dirnames, filenames in os.walk(target, onerror=_raise_walk_error):
        dirnames[:] = sorted(d for d in dirnames if d not in _IGNORE_DIRS)
        root_path = Path(root)
        for name in sorted(filenames):
            candidate = root_path / name
            if candidate.suffix.lower() in extensions:
                files.append(candidate)
    files.sort()
    return files


def _read_text_arg(value: str | None) -> str:
    if value is not None:
        return value
    try:
        return sys.stdin.read()
    except (OSError, UnicodeDecodeError) as exc:
        raise _CliInputError(f"failed to read standard input: {exc}") from exc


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


def _cmd_script_qa(args: argparse.Namespace) -> int:
    text = _read_text_arg(args.text)
    findings = audit_script_qa(text, lang=args.lang)
    if args.json:
        _emit_json([f.to_dict() for f in findings])
    else:
        if not findings:
            print("OK: no script QA issues found.")
        for f in findings:
            extra = f" [{f.snippet}]" if f.snippet else ""
            print(f"{f.severity.upper()} {f.script} {f.code} @{f.index}{extra}: {f.message}")
    return 0 if not findings else 1


def _audit_and_fix_markup_content(
    path: Path,
    content: str,
    *,
    fix: bool,
    findings: list[MarkupFinding],
    fixed_files: list[dict[str, Any]],
) -> str:
    rel = str(path)
    is_css = path.suffix.lower() in _CSS_EXTENSIONS
    if fix:
        fixed_content, fix_count = fix_css(content) if is_css else fix_html_markup(content)
        if fix_count > 0 and fixed_content != content:
            atomic_write_text(path, fixed_content)
            fixed_files.append({"file": rel, "fixes": fix_count})
            content = fixed_content

    if is_css:
        findings.extend(audit_css(content, filename=rel))
    else:
        findings.extend(audit_html_markup(content, filename=rel))
    return content


def _process_markup_files(
    paths: list[Path],
    *,
    fix: bool = False,
) -> tuple[list[MarkupFinding], list[dict[str, Any]]]:
    findings: list[MarkupFinding] = []
    fixed_files: list[dict[str, Any]] = []
    for target in paths:
        for path in _iter_files(target, _CSS_EXTENSIONS | _HTML_EXTENSIONS):
            try:
                content = _read_utf8_file(path)
            except (OSError, UnicodeDecodeError) as exc:
                raise OSError(f"{path}: {exc}") from exc

            _audit_and_fix_markup_content(
                path,
                content,
                fix=fix,
                findings=findings,
                fixed_files=fixed_files,
            )
    return findings, fixed_files


def _cmd_audit_css(args: argparse.Namespace) -> int:
    paths = [Path(p) for p in args.paths]
    for path in paths:
        if not path.exists():
            return _error(f"path not found: {path}")

    try:
        findings, fixed_files = _process_markup_files(paths, fix=args.fix)
    except OSError as exc:
        return _error(str(exc))

    total_fixes = sum(entry["fixes"] for entry in fixed_files)
    if args.json:
        if args.fix:
            _emit_json(
                {
                    "fixed_files": fixed_files,
                    "total_fixes": total_fixes,
                    "remaining_findings": [f.to_dict() for f in findings],
                }
            )
        else:
            _emit_json([f.to_dict() for f in findings])
    else:
        if total_fixes > 0:
            print(f"Fixed {total_fixes} issue(s) across {len(fixed_files)} file(s).")
        if not findings:
            msg = (
                "OK: no remaining RTL CSS/HTML findings."
                if total_fixes > 0
                else "OK: no RTL CSS/HTML findings."
            )
            print(msg)
        for f in findings:
            loc = f"{f.file}:{f.line}:{f.column}" if f.file else f"{f.line}:{f.column}"
            print(f"{f.severity.upper()} {loc} {f.code}: {f.message} -> {f.suggestion}")
    return 0 if not findings else 1


def _load_json_object(path: Path) -> dict[str, Any]:
    raw = _read_utf8_file(path)
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError(f"locale file must contain a top-level JSON object: {path}")
    return data


def _cmd_audit_i18n(args: argparse.Namespace) -> int:
    target_path = Path(args.target)
    source_path = Path(args.source) if args.source else None
    is_target_po = target_path.suffix.lower() in _PO_EXTENSIONS

    if source_path is None and not is_target_po:
        return _error("--source is required when auditing JSON locale files")

    paths_to_check = [target_path] if source_path is None else [source_path, target_path]
    for path in paths_to_check:
        if not path.exists():
            return _error(f"file not found: {path}")
        if not path.is_file():
            return _error(f"expected a file, got directory or special path: {path}")

    if source_path is not None and (source_path.suffix.lower() in _PO_EXTENSIONS) != is_target_po:
        return _error(
            f"source and target must use the same format (.json or .po/.pot): "
            f"{source_path} vs {target_path}"
        )

    if is_target_po:
        try:
            target_catalog = parse_po(_read_utf8_file(target_path))
            source_catalog = (
                parse_po(_read_utf8_file(source_path)) if source_path is not None else None
            )
        except (OSError, UnicodeDecodeError, ValueError) as exc:
            return _error(f"invalid PO file: {exc}")
        findings = audit_po_catalog(
            target_catalog,
            source=source_catalog,
            target_lang=args.lang,
        )
    else:
        assert source_path is not None
        loaded: dict[Path, dict[str, Any]] = {}
        for path in (source_path, target_path):
            try:
                loaded[path] = _load_json_object(path)
            except json.JSONDecodeError as exc:
                return _error(f"invalid JSON in {path}: {exc}")
            except (OSError, UnicodeDecodeError, ValueError) as exc:
                return _error(f"{path}: {exc}")
        findings = audit_locale_pair(
            loaded[source_path],
            loaded[target_path],
            target_lang=args.lang or "ar",
        )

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
        return _error(str(exc))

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
            return _error(f"path not found: {root}")

    markup_exts = _CSS_EXTENSIONS | _HTML_EXTENSIONS
    text_exts = markup_exts | _PO_EXTENSIONS | {".json", ".md", ".txt", ".py", ".js", ".ts"}
    markup_findings: list[MarkupFinding] = []
    fixed_files: list[dict[str, Any]] = []
    bidi_findings: list[dict[str, Any]] = []

    for root in roots:
        try:
            files = _iter_files(root, text_exts)
        except OSError as exc:
            return _error(str(exc))

        for path in files:
            ext = path.suffix.lower()
            is_markup = ext in markup_exts
            try:
                content = _read_utf8_file(path)
            except UnicodeDecodeError as exc:
                if is_markup:
                    return _error(f"{path}: {exc}")
                continue
            except OSError as exc:
                return _error(f"{path}: {exc}")

            rel = str(path)
            if is_markup:
                content = _audit_and_fix_markup_content(
                    path,
                    content,
                    fix=args.fix,
                    findings=markup_findings,
                    fixed_files=fixed_files,
                )

            for finding in check_bidi_controls(content):
                entry = finding.to_dict()
                entry["file"] = rel
                bidi_findings.append(entry)

    total = len(markup_findings) + len(bidi_findings)
    total_fixes = sum(entry["fixes"] for entry in fixed_files)
    if args.json:
        payload: dict[str, Any] = {
            "paths": [str(r) for r in roots],
            "total_findings": total,
            "markup_findings": [f.to_dict() for f in markup_findings],
            "bidi_findings": bidi_findings,
        }
        if args.fix:
            payload["fixed_files"] = fixed_files
            payload["total_fixes"] = total_fixes
        _emit_json(payload)
    else:
        if total_fixes > 0:
            print(f"Fixed {total_fixes} issue(s) across {len(fixed_files)} file(s).")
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

    p_script = sub.add_parser(
        "script-qa",
        help="Run Ethiopic (Amharic/Tigrinya) and Amazigh (Tifinagh) script QA rules.",
    )
    p_script.add_argument("text", nargs="?", help="Input text (reads stdin if omitted).")
    p_script.add_argument(
        "--lang",
        default="",
        help="Optional BCP 47 language code (e.g. am, ti, zgh).",
    )
    p_script.add_argument("--json", action="store_true", help="Emit JSON output.")
    p_script.set_defaults(func=_cmd_script_qa)

    p_css = sub.add_parser("audit-css", help="Audit CSS/SCSS and HTML files for RTL readiness.")
    p_css.add_argument("paths", nargs="+", help="Files or directories to scan.")
    p_css.add_argument(
        "--fix",
        action="store_true",
        help="Atomically rewrite physical CSS declarations and RTL HTML dir attributes in place.",
    )
    p_css.add_argument("--json", action="store_true", help="Emit JSON output.")
    p_css.set_defaults(func=_cmd_audit_css)

    p_i18n = sub.add_parser(
        "audit-i18n",
        help="Audit a target JSON or gettext PO localization bundle.",
    )
    p_i18n.add_argument(
        "--source",
        required=False,
        help="Source JSON/PO/POT locale file (required for JSON; optional for PO).",
    )
    p_i18n.add_argument(
        "--target",
        required=True,
        help="Target JSON or PO locale file (e.g. ar.json or ar.po).",
    )
    p_i18n.add_argument(
        "--lang",
        default=None,
        help="Target BCP 47 language code (defaults to PO Language header or 'ar').",
    )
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
    p_scan.add_argument(
        "--fix",
        action="store_true",
        help="Atomically apply safe RTL CSS/HTML fixes before reporting remaining findings.",
    )
    p_scan.add_argument("--json", action="store_true", help="Emit JSON output.")
    p_scan.set_defaults(func=_cmd_scan)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point returning an integer exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)
    handler = args.func
    try:
        return int(handler(args))
    except _CliInputError as exc:
        return _error(str(exc))
    except BrokenPipeError:
        return 0
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
