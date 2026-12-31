"""Zero-dependency Model Context Protocol (MCP) JSON-RPC 2.0 stdio server for qalam."""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, BinaryIO, cast

from .bidi import check_bidi_safety, isolate_ltr_tokens
from .calendars import CalendarName, convert_date
from .css_audit import audit_css, audit_html_markup, fix_css, fix_html_markup
from .locale_audit import audit_locale_pair, audit_po_catalog, parse_po
from .normalize import DigitStyle, detect_digit_styles, normalize_arabic
from .scanner import (
    HTML_EXTENSIONS,
    PO_EXTENSIONS,
    process_markup_files,
    read_utf8_file,
    scan_project_paths,
)
from .script_qa import audit_script_qa

DEFAULT_PROTOCOL_VERSION = "2024-11-05"
SUPPORTED_PROTOCOL_VERSIONS = frozenset({"2024-11-05", "2025-03-26", "2025-06-18"})

_JSONRPC_PARSE_ERROR = -32700
_JSONRPC_INVALID_REQUEST = -32600
_JSONRPC_METHOD_NOT_FOUND = -32601
_JSONRPC_INVALID_PARAMS = -32602
_JSONRPC_INTERNAL_ERROR = -32603

_VALID_DIGITS = frozenset({"keep", "western", "eastern", "extended"})
_VALID_CALENDARS = frozenset({"gregorian", "hijri", "ethiopian"})


@dataclass(frozen=True)
class McpToolDefinition:
    """Metadata and JSON Schema for a single MCP tool exposed by qalam."""

    name: str
    description: str
    input_schema: dict[str, Any]
    handler: Callable[[QalamMcpServer, dict[str, Any]], dict[str, Any]]

    def to_mcp_dict(self) -> dict[str, Any]:
        """Serialize tool definition for ``tools/list`` responses."""
        return {
            "name": self.name,
            "description": self.description,
            "inputSchema": self.input_schema,
        }


def _require_str(args: dict[str, Any], key: str, *, allow_empty: bool = True) -> str:
    value = args.get(key)
    if not isinstance(value, str):
        raise ValueError(f"'{key}' must be a string")
    if not allow_empty and not value:
        raise ValueError(f"'{key}' must be a non-empty string")
    return value


def _optional_str(args: dict[str, Any], key: str, default: str | None = None) -> str | None:
    if key not in args or args[key] is None:
        return default
    value = args[key]
    if not isinstance(value, str):
        raise ValueError(f"'{key}' must be a string")
    return value


def _optional_bool(args: dict[str, Any], key: str, default: bool) -> bool:
    if key not in args or args[key] is None:
        return default
    value = args[key]
    if not isinstance(value, bool):
        raise ValueError(f"'{key}' must be a boolean")
    return value


def _optional_str_list(args: dict[str, Any], key: str, default: list[str]) -> list[str]:
    if key not in args or args[key] is None:
        return default
    value = args[key]
    if not isinstance(value, list) or not all(isinstance(item, str) and item for item in value):
        raise ValueError(f"'{key}' must be an array of non-empty strings")
    return list(value)


def _tool_normalize(_server: QalamMcpServer, args: dict[str, Any]) -> dict[str, Any]:
    text = _require_str(args, "text")
    digits_raw = _optional_str(args, "digits", "keep")
    assert digits_raw is not None
    if digits_raw not in _VALID_DIGITS:
        raise ValueError(f"'digits' must be one of {sorted(_VALID_DIGITS)}")
    digits = cast(DigitStyle, digits_raw)

    normalized = normalize_arabic(
        text,
        strip_harakat=_optional_bool(args, "strip_diacritics", False),
        remove_tatweel=_optional_bool(args, "remove_tatweel", True),
        unify_alef=_optional_bool(args, "unify_alef", True),
        unify_yeh=_optional_bool(args, "unify_yeh", True),
        unify_kaf=_optional_bool(args, "unify_kaf", True),
        unify_ta_marbuta=_optional_bool(args, "unify_ta_marbuta", False),
        digits=digits,
        remove_bidi_controls=_optional_bool(args, "remove_bidi_controls", False),
        collapse_whitespace=_optional_bool(args, "collapse_whitespace", False),
    )
    return {
        "normalized": normalized,
        "digit_styles_before": sorted(detect_digit_styles(text)),
        "digit_styles_after": sorted(detect_digit_styles(normalized)),
    }


def _tool_bidi_check(_server: QalamMcpServer, args: dict[str, Any]) -> dict[str, Any]:
    text = _require_str(args, "text")
    check_tokens = _optional_bool(args, "check_unisolated_tokens", True)
    report = check_bidi_safety(text, check_unisolated_tokens=check_tokens)
    return report.to_dict()


def _tool_bidi_isolate(_server: QalamMcpServer, args: dict[str, Any]) -> dict[str, Any]:
    text = _require_str(args, "text")
    use_fsi = _optional_bool(args, "use_fsi", False)
    isolated = isolate_ltr_tokens(text, use_fsi=use_fsi)
    return {
        "isolated": isolated,
        "changed": isolated != text,
    }


def _tool_script_qa(_server: QalamMcpServer, args: dict[str, Any]) -> dict[str, Any]:
    text = _require_str(args, "text")
    lang = _optional_str(args, "lang", "") or ""
    findings = audit_script_qa(text, lang=lang)
    return {
        "is_clean": not findings,
        "finding_count": len(findings),
        "findings": [f.to_dict() for f in findings],
    }


def _looks_like_html(content: str, filename: str) -> bool:
    if filename:
        suffix = Path(filename).suffix.lower()
        if suffix in HTML_EXTENSIONS:
            return True
        if suffix in {".css", ".scss", ".sass", ".less"}:
            return False
    lowered = content.lstrip().lower()
    return "<html" in lowered or lowered.startswith("<!doctype html")


def _tool_audit_css(server: QalamMcpServer, args: dict[str, Any]) -> dict[str, Any]:
    content = _optional_str(args, "content")
    path_raw = _optional_str(args, "path")
    fix = _optional_bool(args, "fix", False)
    ignore = _optional_str_list(args, "ignore", [])

    if (content is None) == (path_raw is None):
        raise ValueError("Provide exactly one of 'content' or 'path'")

    if content is not None:
        filename = _optional_str(args, "filename", "") or ""
        is_html = _looks_like_html(content, filename)
        fixed_content: str | None = None
        fix_count = 0
        audited_text = content
        if fix:
            fixed_content, fix_count = fix_html_markup(content) if is_html else fix_css(content)
            audited_text = fixed_content

        findings = (
            audit_html_markup(audited_text, filename=filename)
            if is_html
            else audit_css(audited_text, filename=filename)
        )
        payload: dict[str, Any] = {
            "kind": "html" if is_html else "css",
            "is_clean": not findings,
            "finding_count": len(findings),
            "findings": [f.to_dict() for f in findings],
        }
        if fix:
            payload["fix_count"] = fix_count
            payload["fixed_content"] = fixed_content
        return payload

    assert path_raw is not None
    target = server.resolve_path(path_raw)
    if not target.exists():
        raise FileNotFoundError(f"path not found: {path_raw}")

    markup_findings, fixed_files = process_markup_files([target], fix=fix, ignore=ignore)
    payload = {
        "path": str(target),
        "is_clean": not markup_findings,
        "finding_count": len(markup_findings),
        "findings": [f.to_dict() for f in markup_findings],
    }
    if fix:
        payload["fixed_files"] = fixed_files
        payload["total_fixes"] = sum(int(item["fixes"]) for item in fixed_files)
    return payload


def _parse_json_object(raw: str, label: str) -> dict[str, Any]:
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError(f"{label} must decode to a JSON object")
    return data


def _tool_audit_i18n(server: QalamMcpServer, args: dict[str, Any]) -> dict[str, Any]:
    target_path_raw = _optional_str(args, "target_path")
    source_path_raw = _optional_str(args, "source_path")
    target_text = _optional_str(args, "target_text")
    source_text = _optional_str(args, "source_text")
    target_messages = args.get("target_messages")
    source_messages = args.get("source_messages")
    fmt = (_optional_str(args, "format", "auto") or "auto").lower()
    target_lang = _optional_str(args, "target_lang")

    if fmt not in {"auto", "json", "po"}:
        raise ValueError("'format' must be one of 'auto', 'json', 'po'")

    using_files = target_path_raw is not None or source_path_raw is not None
    using_inline = (
        target_text is not None
        or source_text is not None
        or target_messages is not None
        or source_messages is not None
    )
    if using_files and using_inline:
        raise ValueError("Do not mix file path arguments with inline text/messages arguments")
    if not using_files and not using_inline:
        raise ValueError("Provide 'target_path' or inline 'target_text' / 'target_messages'")

    if using_files:
        if target_path_raw is None:
            raise ValueError("'target_path' is required when auditing files")
        target_path = server.resolve_path(target_path_raw)
        if not target_path.exists() or not target_path.is_file():
            raise FileNotFoundError(f"target file not found: {target_path_raw}")

        source_path: Path | None = None
        if source_path_raw is not None:
            source_path = server.resolve_path(source_path_raw)
            if not source_path.exists() or not source_path.is_file():
                raise FileNotFoundError(f"source file not found: {source_path_raw}")

        is_po = target_path.suffix.lower() in PO_EXTENSIONS if fmt == "auto" else fmt == "po"
        if is_po:
            if (
                source_path is not None
                and source_path.suffix.lower() not in PO_EXTENSIONS
                and fmt == "auto"
            ):
                raise ValueError("source_path and target_path must use the same format")
            target_catalog = parse_po(read_utf8_file(target_path))
            source_catalog = parse_po(read_utf8_file(source_path)) if source_path else None
            findings = audit_po_catalog(
                target_catalog, source=source_catalog, target_lang=target_lang
            )
        else:
            if source_path is None:
                raise ValueError("'source_path' is required when auditing JSON locale files")
            src_obj = _parse_json_object(read_utf8_file(source_path), "source_path")
            tgt_obj = _parse_json_object(read_utf8_file(target_path), "target_path")
            findings = audit_locale_pair(src_obj, tgt_obj, target_lang=target_lang or "ar")
    else:
        if target_messages is not None or source_messages is not None:
            if fmt == "po":
                raise ValueError("'target_messages'/'source_messages' require JSON format")
            if not isinstance(source_messages, dict) or not isinstance(target_messages, dict):
                raise ValueError(
                    "Both 'source_messages' and 'target_messages' must be JSON objects"
                )
            findings = audit_locale_pair(
                source_messages,
                target_messages,
                target_lang=target_lang or "ar",
            )
        else:
            if target_text is None:
                raise ValueError("'target_text' is required for inline text auditing")
            inferred_po = fmt == "po" or (
                fmt == "auto"
                and ("msgid " in target_text or "msgstr" in target_text)
                and not target_text.lstrip().startswith("{")
            )
            if inferred_po:
                target_catalog = parse_po(target_text)
                source_catalog = parse_po(source_text) if source_text is not None else None
                findings = audit_po_catalog(
                    target_catalog,
                    source=source_catalog,
                    target_lang=target_lang,
                )
            else:
                if source_text is None:
                    raise ValueError("'source_text' is required when auditing inline JSON")
                src_obj = _parse_json_object(source_text, "source_text")
                tgt_obj = _parse_json_object(target_text, "target_text")
                findings = audit_locale_pair(src_obj, tgt_obj, target_lang=target_lang or "ar")

    return {
        "is_clean": not findings,
        "finding_count": len(findings),
        "findings": [f.to_dict() for f in findings],
    }


def _tool_convert_date(_server: QalamMcpServer, args: dict[str, Any]) -> dict[str, Any]:
    date_str = _require_str(args, "date", allow_empty=False)
    source_raw = _optional_str(args, "source", "gregorian")
    assert source_raw is not None
    if source_raw not in _VALID_CALENDARS:
        raise ValueError(f"'source' must be one of {sorted(_VALID_CALENDARS)}")
    source = cast(CalendarName, source_raw)
    converted = convert_date(date_str, source=source)
    return {
        name: {
            "date": cal.isoformat(),
            "year": cal.year,
            "month": cal.month,
            "day": cal.day,
            "month_name": cal.month_name,
        }
        for name, cal in converted.items()
    }


def _tool_scan_project(server: QalamMcpServer, args: dict[str, Any]) -> dict[str, Any]:
    raw_paths = _optional_str_list(args, "paths", ["."])
    if not raw_paths:
        raise ValueError("'paths' must not be empty")
    fix = _optional_bool(args, "fix", False)
    ignore = _optional_str_list(args, "ignore", [])

    roots: list[Path] = []
    for raw in raw_paths:
        resolved = server.resolve_path(raw)
        if not resolved.exists():
            raise FileNotFoundError(f"path not found: {raw}")
        roots.append(resolved)

    result = scan_project_paths(roots, fix=fix, ignore=ignore)
    return result.to_dict(include_fixes=fix)


MCP_TOOLS: tuple[McpToolDefinition, ...] = (
    McpToolDefinition(
        name="qalam_normalize",
        description=(
            "Normalize Arabic/MENA text (Alef, Yeh, Kaf, optional Ta Marbuta), "
            "strip harakat/tatweel/BiDi controls, and convert digits between Western, "
            "Eastern Arabic-Indic, and Extended Arabic-Indic."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Input text to normalize."},
                "digits": {
                    "type": "string",
                    "enum": ["keep", "western", "eastern", "extended"],
                    "default": "keep",
                    "description": "Target decimal digit system.",
                },
                "strip_diacritics": {"type": "boolean", "default": False},
                "remove_tatweel": {"type": "boolean", "default": True},
                "unify_alef": {"type": "boolean", "default": True},
                "unify_yeh": {"type": "boolean", "default": True},
                "unify_kaf": {"type": "boolean", "default": True},
                "unify_ta_marbuta": {"type": "boolean", "default": False},
                "remove_bidi_controls": {"type": "boolean", "default": False},
                "collapse_whitespace": {"type": "boolean", "default": False},
            },
            "required": ["text"],
            "additionalProperties": False,
        },
        handler=_tool_normalize,
    ),
    McpToolDefinition(
        name="qalam_bidi_check",
        description=(
            "Check text for Trojan Source / dangerous BiDi overrides, unbalanced directional "
            "isolates/embeddings, unisolated LTR tokens in RTL strings, and MENA/Africa scripts."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Input text to inspect."},
                "check_unisolated_tokens": {"type": "boolean", "default": True},
            },
            "required": ["text"],
            "additionalProperties": False,
        },
        handler=_tool_bidi_check,
    ),
    McpToolDefinition(
        name="qalam_bidi_isolate",
        description=(
            "Wrap unisolated LTR tokens (URLs, emails, phone numbers, placeholders) inside "
            "RTL text with LRI/PDI (or FSI/PDI) directional isolates."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Input text to isolate."},
                "use_fsi": {"type": "boolean", "default": False},
            },
            "required": ["text"],
            "additionalProperties": False,
        },
        handler=_tool_bidi_isolate,
    ),
    McpToolDefinition(
        name="qalam_script_qa",
        description=(
            "Run Ethiopian (Ethiopic/Ge'ez for Amharic/Tigrinya) and Amazigh (Tifinagh) "
            "script QA checks for combining marks, punctuation, numerals, and mixed-script tokens."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Text to audit."},
                "lang": {
                    "type": "string",
                    "default": "",
                    "description": "Optional BCP 47 language code (e.g. 'am', 'ti', 'zgh').",
                },
            },
            "required": ["text"],
            "additionalProperties": False,
        },
        handler=_tool_script_qa,
    ),
    McpToolDefinition(
        name="qalam_audit_css",
        description=(
            "Audit CSS/SCSS/LESS/SASS or HTML markup (inline 'content' or workspace 'path') "
            "for physical directional properties and HTML dir/lang consistency."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "content": {"type": "string", "description": "Inline CSS or HTML string to audit."},
                "filename": {
                    "type": "string",
                    "default": "",
                    "description": (
                        "Optional filename hint (e.g. 'styles.css' or 'index.html') "
                        "for inline content."
                    ),
                },
                "path": {
                    "type": "string",
                    "description": (
                        "File or directory path to audit (mutually exclusive with 'content')."
                    ),
                },
                "fix": {
                    "type": "boolean",
                    "default": False,
                    "description": (
                        "Return fixed_content (for inline) or atomically rewrite files (for path)."
                    ),
                },
                "ignore": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional directory names, paths, or globs to exclude.",
                },
            },
            "additionalProperties": False,
        },
        handler=_tool_audit_css,
    ),
    McpToolDefinition(
        name="qalam_audit_i18n",
        description=(
            "Audit JSON locale bundles or gettext .po/.pot catalogs for missing keys, "
            "placeholder parity, fuzzy entries, mixed digits, BiDi safety, CLDR plurals, "
            "and Ethiopic/Tifinagh script QA."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "source_path": {"type": "string", "description": "Source JSON/PO/POT file path."},
                "target_path": {"type": "string", "description": "Target JSON/PO file path."},
                "source_text": {
                    "type": "string",
                    "description": "Inline source JSON or PO/POT string.",
                },
                "target_text": {
                    "type": "string",
                    "description": "Inline target JSON or PO string.",
                },
                "source_messages": {"type": "object", "description": "Inline source JSON object."},
                "target_messages": {"type": "object", "description": "Inline target JSON object."},
                "target_lang": {
                    "type": "string",
                    "description": (
                        "Target BCP 47 language code (e.g. 'ar', 'fr', 'sw', 'am', 'zgh')."
                    ),
                },
                "format": {
                    "type": "string",
                    "enum": ["auto", "json", "po"],
                    "default": "auto",
                },
            },
            "additionalProperties": False,
        },
        handler=_tool_audit_i18n,
    ),
    McpToolDefinition(
        name="qalam_convert_date",
        description=(
            "Convert a YYYY-MM-DD date offline across Gregorian, Islamic (tabular Hijri), "
            "and Ethiopian (Ge'ez) calendars."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "date": {"type": "string", "description": "Date formatted as YYYY-MM-DD."},
                "source": {
                    "type": "string",
                    "enum": ["gregorian", "hijri", "ethiopian"],
                    "default": "gregorian",
                },
            },
            "required": ["date"],
            "additionalProperties": False,
        },
        handler=_tool_convert_date,
    ),
    McpToolDefinition(
        name="qalam_scan_project",
        description=(
            "Scan project files or directories for RTL CSS/HTML issues and BiDi control risks, "
            "with optional atomic auto-fixing of physical CSS and RTL HTML attributes."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "paths": {
                    "type": "array",
                    "items": {"type": "string"},
                    "default": ["."],
                    "description": "Files or directories to scan.",
                },
                "fix": {
                    "type": "boolean",
                    "default": False,
                    "description": (
                        "Atomically apply safe RTL CSS/HTML fixes before reporting "
                        "remaining findings."
                    ),
                },
                "ignore": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional directory names, paths, or globs to exclude.",
                },
            },
            "additionalProperties": False,
        },
        handler=_tool_scan_project,
    ),
)

_TOOLS_BY_NAME: dict[str, McpToolDefinition] = {tool.name: tool for tool in MCP_TOOLS}


def _jsonrpc_result(req_id: Any, result: Any) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _jsonrpc_error(req_id: Any, code: int, message: str) -> dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": code, "message": message},
    }


def _tool_text_result(payload: Any, *, is_error: bool = False) -> dict[str, Any]:
    text = (
        payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False, indent=2)
    )
    return {
        "content": [{"type": "text", "text": text}],
        "isError": is_error,
    }


class QalamMcpServer:
    """Stateless-friendly JSON-RPC 2.0 MCP server exposing qalam tools over stdio."""

    def __init__(self, *, root_dir: Path | str | None = None, version: str = "0.1.0") -> None:
        self.root_dir: Path | None = Path(root_dir).resolve() if root_dir is not None else None
        self.version = version
        self.initialized = False

    def resolve_path(self, raw_path: str) -> Path:
        """Resolve ``raw_path``, enforcing workspace containment when ``root_dir`` is set."""
        if not raw_path:
            raise ValueError("path must not be empty")
        if self.root_dir is None:
            return Path(raw_path)

        candidate_raw = Path(raw_path)
        candidate = (
            candidate_raw.resolve()
            if candidate_raw.is_absolute()
            else (self.root_dir / candidate_raw).resolve()
        )
        if not candidate.is_relative_to(self.root_dir):
            raise ValueError(f"path '{raw_path}' escapes configured root '{self.root_dir}'")
        return candidate

    def handle_message(self, message: Any) -> dict[str, Any] | None:
        """Process a single decoded JSON-RPC 2.0 message and return a response or ``None``."""
        if not isinstance(message, dict):
            return _jsonrpc_error(
                None, _JSONRPC_INVALID_REQUEST, "Invalid Request: expected object"
            )

        has_id = "id" in message
        req_id = message.get("id")
        if message.get("jsonrpc") != "2.0":
            return _jsonrpc_error(
                req_id if has_id else None,
                _JSONRPC_INVALID_REQUEST,
                "Invalid Request: jsonrpc must be '2.0'",
            )

        method = message.get("method")
        if not isinstance(method, str) or not method:
            return _jsonrpc_error(
                req_id if has_id else None,
                _JSONRPC_INVALID_REQUEST,
                "Invalid Request: method must be a non-empty string",
            )

        params = message.get("params")
        if params is not None and not isinstance(params, dict):
            if not has_id:
                return None
            return _jsonrpc_error(
                req_id,
                _JSONRPC_INVALID_PARAMS,
                "Invalid params: expected object",
            )
        param_dict: dict[str, Any] = params if isinstance(params, dict) else {}

        if method in {"notifications/initialized", "initialized", "notifications/cancelled"}:
            if method in {"notifications/initialized", "initialized"}:
                self.initialized = True
            return None

        if not has_id:
            # Unrecognized notification: JSON-RPC 2.0 specifies no response.
            return None

        if method == "initialize":
            client_version = param_dict.get("protocolVersion")
            negotiated = (
                client_version
                if isinstance(client_version, str) and client_version in SUPPORTED_PROTOCOL_VERSIONS
                else DEFAULT_PROTOCOL_VERSION
            )
            return _jsonrpc_result(
                req_id,
                {
                    "protocolVersion": negotiated,
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {"name": "qalam", "version": self.version},
                    "instructions": (
                        "Use qalam tools to audit and fix RTL CSS/HTML, detect BiDi/Trojan Source "
                        "risks, normalize Arabic/MENA text, validate Ethiopic/Tifinagh scripts, "
                        "audit JSON/PO bundles, and convert Gregorian/Hijri/Ethiopian dates."
                    ),
                },
            )

        if method == "ping":
            return _jsonrpc_result(req_id, {})

        if method == "tools/list":
            return _jsonrpc_result(
                req_id,
                {"tools": [tool.to_mcp_dict() for tool in MCP_TOOLS]},
            )

        if method == "tools/call":
            return self._handle_tool_call(req_id, param_dict)

        return _jsonrpc_error(req_id, _JSONRPC_METHOD_NOT_FOUND, f"Method not found: {method}")

    def _handle_tool_call(self, req_id: Any, params: dict[str, Any]) -> dict[str, Any]:
        name = params.get("name")
        if not isinstance(name, str) or not name:
            return _jsonrpc_error(
                req_id,
                _JSONRPC_INVALID_PARAMS,
                "Invalid params: 'name' must be a non-empty string",
            )

        tool = _TOOLS_BY_NAME.get(name)
        if tool is None:
            return _jsonrpc_error(req_id, _JSONRPC_INVALID_PARAMS, f"Unknown tool: {name}")

        raw_args = params.get("arguments")
        if raw_args is None:
            arguments: dict[str, Any] = {}
        elif isinstance(raw_args, dict):
            arguments = raw_args
        else:
            return _jsonrpc_error(
                req_id,
                _JSONRPC_INVALID_PARAMS,
                "Invalid params: 'arguments' must be an object",
            )

        try:
            payload = tool.handler(self, arguments)
        except (
            ValueError,
            FileNotFoundError,
            OSError,
            UnicodeDecodeError,
            json.JSONDecodeError,
        ) as exc:
            return _jsonrpc_result(req_id, _tool_text_result(f"Error: {exc}", is_error=True))
        except Exception as exc:  # pragma: no cover - defensive boundary
            return _jsonrpc_error(req_id, _JSONRPC_INTERNAL_ERROR, f"Internal error: {exc}")

        return _jsonrpc_result(req_id, _tool_text_result(payload, is_error=False))

    def serve_stdio(
        self,
        stdin: BinaryIO | None = None,
        stdout: BinaryIO | None = None,
    ) -> int:
        """Run the MCP JSON-RPC 2.0 loop over binary ``stdin``/``stdout`` streams."""
        in_stream: BinaryIO = stdin if stdin is not None else sys.stdin.buffer
        out_stream: BinaryIO = stdout if stdout is not None else sys.stdout.buffer

        while True:
            framed, raw_payload = _read_next_message(in_stream)
            if raw_payload is None:
                return 0

            response: dict[str, Any] | None
            try:
                decoded = json.loads(raw_payload.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                response = _jsonrpc_error(None, _JSONRPC_PARSE_ERROR, f"Parse error: {exc}")
            else:
                response = self.handle_message(decoded)

            if response is not None:
                _write_message(out_stream, response, framed=framed)


def _read_next_message(stream: BinaryIO) -> tuple[bool, bytes | None]:
    """Read either a ``Content-Length`` framed payload or a newline-delimited JSON line."""
    while True:
        line = stream.readline()
        if not line:
            return False, None
        stripped = line.strip()
        if not stripped:
            continue

        lowered = stripped.lower()
        if lowered.startswith(b"content-length:"):
            length = _parse_content_length_header(stripped)
            while True:
                header_line = stream.readline()
                if not header_line:
                    return True, None
                header_stripped = header_line.strip()
                if not header_stripped:
                    break
                if header_stripped.lower().startswith(b"content-length:"):
                    length = _parse_content_length_header(header_stripped)
            if length < 0:
                return True, b""
            body = stream.read(length)
            return True, body if body else None

        return False, stripped


def _parse_content_length_header(line: bytes) -> int:
    try:
        _, raw_len = line.split(b":", 1)
        return int(raw_len.strip())
    except ValueError:
        return -1


def _write_message(stream: BinaryIO, payload: dict[str, Any], *, framed: bool) -> None:
    encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    if framed:
        header = f"Content-Length: {len(encoded)}\r\n\r\n".encode("ascii")
        stream.write(header + encoded)
    else:
        stream.write(encoded + b"\n")
    stream.flush()
