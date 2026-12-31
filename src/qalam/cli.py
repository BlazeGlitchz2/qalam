"""Command-line interface for qalam."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

from .bidi import check_bidi_safety, isolate_ltr_tokens
from .calendars import CalendarName, convert_date
from .config import (
    ConfigError,
    FailOnMode,
    QalamConfig,
    merge_ignore_patterns,
    resolve_config,
)
from .locale_audit import audit_locale_pair, audit_po_catalog, parse_po
from .mcp import QalamMcpServer
from .normalize import DigitStyle, normalize_arabic
from .scanner import (
    PO_EXTENSIONS as _PO_EXTENSIONS,
)
from .scanner import (
    atomic_write_text,
    process_markup_files,
    read_utf8_file,
    scan_project_paths,
)
from .script_qa import audit_script_qa

__all__ = ["atomic_write_text", "build_parser", "main"]


class _CliInputError(Exception):
    """Raised when CLI input cannot be read or decoded."""


def _error(message: str) -> int:
    print(f"Error: {message}", file=sys.stderr)
    return 2


def _read_utf8_file(path: Path) -> str:
    return read_utf8_file(path)


def _read_text_arg(value: str | None) -> str:
    if value is not None:
        return value
    try:
        return sys.stdin.read()
    except (OSError, UnicodeDecodeError) as exc:
        raise _CliInputError(f"failed to read standard input: {exc}") from exc


def _emit_json(payload: Any) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def _exit_code_for_severities(severities: Iterable[str], fail_on: FailOnMode) -> int:
    sev_list = list(severities)
    if not sev_list:
        return 0
    if fail_on == "error":
        return 1 if any(sev == "error" for sev in sev_list) else 0
    return 1


def _resolve_fail_on(args: argparse.Namespace, config: QalamConfig) -> FailOnMode:
    value: FailOnMode | None = getattr(args, "fail_on", None)
    return value if value is not None else config.fail_on


def _cmd_normalize(args: argparse.Namespace, config: QalamConfig) -> int:
    text = _read_text_arg(args.text)
    digits: DigitStyle = args.digits or config.digits or "keep"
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


def _cmd_bidi_check(args: argparse.Namespace, config: QalamConfig) -> int:
    text = _read_text_arg(args.text)
    no_token_check = (
        args.no_token_check if args.no_token_check is not None else bool(config.no_token_check)
    )
    report = check_bidi_safety(text, check_unisolated_tokens=not no_token_check)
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
    return _exit_code_for_severities(
        (f.severity for f in report.findings),
        _resolve_fail_on(args, config),
    )


def _cmd_bidi_isolate(args: argparse.Namespace, config: QalamConfig) -> int:
    text = _read_text_arg(args.text)
    use_fsi = args.fsi if args.fsi is not None else bool(config.fsi)
    print(isolate_ltr_tokens(text, use_fsi=use_fsi))
    return 0


def _cmd_script_qa(args: argparse.Namespace, config: QalamConfig) -> int:
    text = _read_text_arg(args.text)
    lang = args.lang if args.lang is not None else (config.default_lang or "")
    findings = audit_script_qa(text, lang=lang)
    if args.json:
        _emit_json([f.to_dict() for f in findings])
    else:
        if not findings:
            print("OK: no script QA issues found.")
        for f in findings:
            extra = f" [{f.snippet}]" if f.snippet else ""
            print(f"{f.severity.upper()} {f.script} {f.code} @{f.index}{extra}: {f.message}")
    return _exit_code_for_severities(
        (f.severity for f in findings),
        _resolve_fail_on(args, config),
    )


def _cmd_audit_css(args: argparse.Namespace, config: QalamConfig) -> int:
    paths = [Path(p) for p in args.paths]
    for path in paths:
        if not path.exists():
            return _error(f"path not found: {path}")

    ignore = merge_ignore_patterns(config, args.ignore)
    try:
        findings, fixed_files = process_markup_files(paths, fix=args.fix, ignore=ignore)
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
    return _exit_code_for_severities(
        (f.severity for f in findings),
        _resolve_fail_on(args, config),
    )


def _load_json_object(path: Path) -> dict[str, Any]:
    raw = _read_utf8_file(path)
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError(f"locale file must contain a top-level JSON object: {path}")
    return data


def _cmd_audit_i18n(args: argparse.Namespace, config: QalamConfig) -> int:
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
        has_po_lang = any(
            k.lower() == "language" and v.strip() for k, v in target_catalog.headers.items()
        )
        po_lang = args.lang or (None if has_po_lang else config.default_lang)
        findings = audit_po_catalog(
            target_catalog,
            source=source_catalog,
            target_lang=po_lang,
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
            target_lang=args.lang or config.default_lang or "ar",
        )

    if args.json:
        _emit_json([f.to_dict() for f in findings])
    else:
        if not findings:
            print("OK: localization bundle passed all checks.")
        for f in findings:
            print(f"{f.severity.upper()} [{f.key}] {f.code}: {f.message}")
    return _exit_code_for_severities(
        (f.severity for f in findings),
        _resolve_fail_on(args, config),
    )


def _cmd_date(args: argparse.Namespace, _config: QalamConfig) -> int:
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


def _cmd_scan(args: argparse.Namespace, config: QalamConfig) -> int:
    raw_roots = args.paths or list(config.scan_paths) or ["."]
    roots = [Path(p) for p in raw_roots]
    for root in roots:
        if not root.exists():
            return _error(f"path not found: {root}")

    ignore = merge_ignore_patterns(config, args.ignore)
    try:
        result = scan_project_paths(roots, fix=args.fix, ignore=ignore)
    except OSError as exc:
        return _error(str(exc))

    total = result.total_findings
    total_fixes = result.total_fixes
    if args.json:
        _emit_json(result.to_dict(include_fixes=args.fix))
    else:
        if total_fixes > 0:
            print(f"Fixed {total_fixes} issue(s) across {len(result.fixed_files)} file(s).")
        target_label = ", ".join(str(r) for r in roots)
        if total == 0:
            print(f"OK: {target_label} passed all qalam checks.")
        else:
            for f in result.markup_findings:
                print(f"{f.severity.upper()} {f.file}:{f.line}:{f.column} {f.code}: {f.message}")
            for entry in result.bidi_findings:
                print(
                    f"{entry['severity'].upper()} {entry['file']}@{entry['index']} "
                    f"{entry['code']}: {entry['message']}"
                )
    severities = [f.severity for f in result.markup_findings] + [
        str(entry["severity"]) for entry in result.bidi_findings
    ]
    return _exit_code_for_severities(severities, _resolve_fail_on(args, config))


def _cmd_mcp(args: argparse.Namespace, _config: QalamConfig) -> int:
    from . import __version__

    root_dir: Path | None = None
    if args.root is not None:
        root_dir = Path(args.root)
        if not root_dir.exists() or not root_dir.is_dir():
            return _error(f"root directory not found: {args.root}")

    server = QalamMcpServer(root_dir=root_dir, version=__version__)
    return server.serve_stdio()


def build_parser() -> argparse.ArgumentParser:
    """Build the top-level ``qalam`` CLI argument parser."""
    from . import __version__

    parser = argparse.ArgumentParser(
        prog="qalam",
        description=(
            "Zero-dependency RTL, BiDi, Arabic/African-script normalization, "
            "localization QA, and offline multi-calendar toolkit."
        ),
    )
    parser.add_argument(
        "-V",
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    top_cfg_group = parser.add_mutually_exclusive_group()
    top_cfg_group.add_argument(
        "--config",
        default=None,
        help="Path to a .qalam.json configuration file.",
    )
    top_cfg_group.add_argument(
        "--no-config",
        action="store_true",
        default=False,
        help="Disable automatic discovery of .qalam.json.",
    )

    config_parent = argparse.ArgumentParser(add_help=False)
    sub_cfg_group = config_parent.add_mutually_exclusive_group()
    sub_cfg_group.add_argument(
        "--config",
        default=argparse.SUPPRESS,
        help="Path to a .qalam.json configuration file.",
    )
    sub_cfg_group.add_argument(
        "--no-config",
        action="store_true",
        default=argparse.SUPPRESS,
        help="Disable automatic discovery of .qalam.json.",
    )

    fail_on_parent = argparse.ArgumentParser(add_help=False)
    fail_on_parent.add_argument(
        "--fail-on",
        choices=("any", "error"),
        default=None,
        help="Exit 1 on 'any' finding (default) or only on 'error' severity.",
    )

    sub = parser.add_subparsers(dest="command", required=True)

    p_norm = sub.add_parser(
        "normalize",
        parents=[config_parent],
        help="Normalize Arabic/MENA text and digits.",
    )
    p_norm.add_argument("text", nargs="?", help="Input text (reads stdin if omitted).")
    p_norm.add_argument(
        "--digits",
        choices=("keep", "western", "eastern", "extended"),
        default=None,
        help="Target decimal digit system (defaults to config or 'keep').",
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

    p_bidi = sub.add_parser(
        "bidi-check",
        parents=[config_parent, fail_on_parent],
        help="Check text for BiDi risks and profile scripts.",
    )
    p_bidi.add_argument("text", nargs="?", help="Input text (reads stdin if omitted).")
    p_bidi.add_argument(
        "--no-token-check",
        action="store_true",
        default=None,
        help="Skip unisolated LTR token warnings.",
    )
    p_bidi.add_argument("--json", action="store_true", help="Emit JSON output.")
    p_bidi.set_defaults(func=_cmd_bidi_check)

    p_iso = sub.add_parser(
        "bidi-isolate",
        parents=[config_parent],
        help="Wrap unisolated LTR tokens in RTL text with LRI/PDI (or FSI/PDI).",
    )
    p_iso.add_argument("text", nargs="?", help="Input text (reads stdin if omitted).")
    p_iso.add_argument(
        "--fsi",
        action="store_true",
        default=None,
        help="Use First-Strong Isolate (U+2068) instead of LRI (U+2066).",
    )
    p_iso.set_defaults(func=_cmd_bidi_isolate)

    p_script = sub.add_parser(
        "script-qa",
        parents=[config_parent, fail_on_parent],
        help="Run Ethiopic (Amharic/Tigrinya) and Amazigh (Tifinagh) script QA rules.",
    )
    p_script.add_argument("text", nargs="?", help="Input text (reads stdin if omitted).")
    p_script.add_argument(
        "--lang",
        default=None,
        help="Optional BCP 47 language code (e.g. am, ti, zgh).",
    )
    p_script.add_argument("--json", action="store_true", help="Emit JSON output.")
    p_script.set_defaults(func=_cmd_script_qa)

    p_css = sub.add_parser(
        "audit-css",
        parents=[config_parent, fail_on_parent],
        help="Audit CSS/SCSS and HTML files for RTL readiness.",
    )
    p_css.add_argument("paths", nargs="+", help="Files or directories to scan.")
    p_css.add_argument(
        "--fix",
        action="store_true",
        help="Atomically rewrite physical CSS declarations and RTL HTML dir attributes in place.",
    )
    p_css.add_argument(
        "--ignore",
        action="append",
        default=[],
        metavar="PATTERN",
        help="Exclude matching directories, paths, or globs (repeatable).",
    )
    p_css.add_argument("--json", action="store_true", help="Emit JSON output.")
    p_css.set_defaults(func=_cmd_audit_css)

    p_i18n = sub.add_parser(
        "audit-i18n",
        parents=[config_parent, fail_on_parent],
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
        help="Target BCP 47 language code (defaults to PO Language header, config, or 'ar').",
    )
    p_i18n.add_argument("--json", action="store_true", help="Emit JSON output.")
    p_i18n.set_defaults(func=_cmd_audit_i18n)

    p_date = sub.add_parser(
        "date",
        parents=[config_parent],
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

    p_scan = sub.add_parser(
        "scan",
        parents=[config_parent, fail_on_parent],
        help="Scan files or directories for RTL markup and BiDi risks.",
    )
    p_scan.add_argument(
        "paths",
        nargs="*",
        help="Directories or files to scan (defaults to config scan_paths or '.').",
    )
    p_scan.add_argument(
        "--fix",
        action="store_true",
        help="Atomically apply safe RTL CSS/HTML fixes before reporting remaining findings.",
    )
    p_scan.add_argument(
        "--ignore",
        action="append",
        default=[],
        metavar="PATTERN",
        help="Exclude matching directories, paths, or globs (repeatable).",
    )
    p_scan.add_argument("--json", action="store_true", help="Emit JSON output.")
    p_scan.set_defaults(func=_cmd_scan)

    p_mcp = sub.add_parser(
        "mcp",
        parents=[config_parent],
        help="Run a zero-dependency Model Context Protocol (MCP) JSON-RPC 2.0 server over stdio.",
    )
    p_mcp.add_argument(
        "--root",
        default=None,
        help="Optional workspace root directory to confine file-based MCP tool calls.",
    )
    p_mcp.set_defaults(func=_cmd_mcp)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point returning an integer exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)
    handler = args.func
    try:
        config = resolve_config(
            config_path=args.config,
            no_config=args.no_config,
        )
        return int(handler(args, config))
    except ConfigError as exc:
        return _error(str(exc))
    except _CliInputError as exc:
        return _error(str(exc))
    except BrokenPipeError:
        return 0
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
