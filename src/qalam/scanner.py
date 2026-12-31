"""Shared filesystem scanning, markup auditing, and atomic file-write helpers."""

from __future__ import annotations

import contextlib
import fnmatch
import os
import stat
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .bidi import check_bidi_controls
from .css_audit import (
    MarkupFinding,
    audit_css,
    audit_html_markup,
    fix_css,
    fix_html_markup,
)

CSS_EXTENSIONS: frozenset[str] = frozenset({".css", ".scss", ".sass", ".less"})
HTML_EXTENSIONS: frozenset[str] = frozenset({".html", ".htm"})
PO_EXTENSIONS: frozenset[str] = frozenset({".po", ".pot"})
SCAN_TEXT_EXTENSIONS: frozenset[str] = (
    CSS_EXTENSIONS
    | HTML_EXTENSIONS
    | PO_EXTENSIONS
    | frozenset({".json", ".md", ".txt", ".py", ".js", ".ts"})
)
IGNORE_DIRS: frozenset[str] = frozenset(
    {".git", "node_modules", ".venv", "venv", "dist", "build", "__pycache__"}
)


@dataclass(frozen=True)
class ProjectScanResult:
    """Structured result of scanning one or more paths for markup and BiDi issues."""

    paths: list[str]
    markup_findings: list[MarkupFinding]
    bidi_findings: list[dict[str, Any]]
    fixed_files: list[dict[str, Any]]

    @property
    def total_findings(self) -> int:
        """Total number of markup and BiDi findings."""
        return len(self.markup_findings) + len(self.bidi_findings)

    @property
    def total_fixes(self) -> int:
        """Total number of applied CSS/HTML fixes."""
        return sum(int(entry["fixes"]) for entry in self.fixed_files)

    def to_dict(self, *, include_fixes: bool = False) -> dict[str, Any]:
        """Serialize scan results for JSON output or MCP tool responses."""
        payload: dict[str, Any] = {
            "paths": self.paths,
            "total_findings": self.total_findings,
            "markup_findings": [f.to_dict() for f in self.markup_findings],
            "bidi_findings": self.bidi_findings,
        }
        if include_fixes:
            payload["fixed_files"] = self.fixed_files
            payload["total_fixes"] = self.total_fixes
        return payload


def read_utf8_file(path: Path) -> str:
    """Read a UTF-8 text file preserving original line endings."""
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


def _normalize_ignore_patterns(
    patterns: Sequence[str] | set[str] | frozenset[str],
) -> tuple[str, ...]:
    normalized: list[str] = []
    for raw in patterns:
        pat = raw.strip().replace("\\", "/")
        while pat.startswith("./"):
            pat = pat[2:]
        pat = pat.rstrip("/")
        if pat:
            normalized.append(pat)
    return tuple(normalized)


def _is_path_ignored(
    candidate: Path,
    base: Path,
    cwd: Path,
    patterns: tuple[str, ...],
) -> bool:
    if not patterns:
        return False

    try:
        rel_base = candidate.relative_to(base).as_posix()
    except ValueError:
        rel_base = candidate.as_posix()

    rel_cwd: str | None = None
    with contextlib.suppress(ValueError):
        rel_cwd = candidate.resolve().relative_to(cwd).as_posix()

    name = candidate.name
    base_parts = rel_base.split("/")
    for pat in patterns:
        if "/" not in pat:
            if fnmatch.fnmatchcase(name, pat) or any(
                fnmatch.fnmatchcase(part, pat) for part in base_parts
            ):
                return True
            continue
        for rel in (rel_base, rel_cwd):
            if rel is None:
                continue
            if rel == pat or rel.startswith(f"{pat}/") or fnmatch.fnmatchcase(rel, pat):
                return True
    return False


def iter_files(
    target: Path,
    extensions: frozenset[str] | set[str],
    *,
    ignore: Sequence[str] | set[str] | frozenset[str] = (),
) -> list[Path]:
    """Deterministically list matching files under ``target`` (skipping ignored dirs/patterns)."""
    patterns = _normalize_ignore_patterns(ignore)
    cwd = Path.cwd().resolve()

    if target.is_file():
        if _is_path_ignored(target, target.parent, cwd, patterns):
            return []
        return [target]
    if not target.is_dir():
        raise OSError(f"unsupported file type: {target}")

    def _raise_walk_error(err: OSError) -> None:
        raise err

    files: list[Path] = []
    for root, dirnames, filenames in os.walk(target, onerror=_raise_walk_error):
        root_path = Path(root)
        kept_dirs: list[str] = []
        for d in sorted(dirnames):
            if d in IGNORE_DIRS:
                continue
            if patterns and _is_path_ignored(root_path / d, target, cwd, patterns):
                continue
            kept_dirs.append(d)
        dirnames[:] = kept_dirs

        for name in sorted(filenames):
            candidate = root_path / name
            if candidate.suffix.lower() not in extensions:
                continue
            if patterns and _is_path_ignored(candidate, target, cwd, patterns):
                continue
            files.append(candidate)
    files.sort()
    return files


def audit_and_fix_markup_content(
    path: Path,
    content: str,
    *,
    fix: bool,
    findings: list[MarkupFinding],
    fixed_files: list[dict[str, Any]],
) -> str:
    """Audit (and optionally atomically fix) a single CSS/SCSS/HTML file's contents."""
    rel = str(path)
    is_css = path.suffix.lower() in CSS_EXTENSIONS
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


def process_markup_files(
    paths: list[Path],
    *,
    fix: bool = False,
    ignore: Sequence[str] | set[str] | frozenset[str] = (),
) -> tuple[list[MarkupFinding], list[dict[str, Any]]]:
    """Audit (and optionally fix) all CSS/SCSS/HTML files under ``paths``."""
    findings: list[MarkupFinding] = []
    fixed_files: list[dict[str, Any]] = []
    markup_exts = CSS_EXTENSIONS | HTML_EXTENSIONS
    for target in paths:
        for path in iter_files(target, markup_exts, ignore=ignore):
            try:
                content = read_utf8_file(path)
            except (OSError, UnicodeDecodeError) as exc:
                raise OSError(f"{path}: {exc}") from exc

            audit_and_fix_markup_content(
                path,
                content,
                fix=fix,
                findings=findings,
                fixed_files=fixed_files,
            )
    return findings, fixed_files


def scan_project_paths(
    roots: list[Path],
    *,
    fix: bool = False,
    ignore: Sequence[str] | set[str] | frozenset[str] = (),
) -> ProjectScanResult:
    """Scan ``roots`` in a single directory walk for RTL markup and BiDi control risks."""
    markup_exts = CSS_EXTENSIONS | HTML_EXTENSIONS
    markup_findings: list[MarkupFinding] = []
    fixed_files: list[dict[str, Any]] = []
    bidi_findings: list[dict[str, Any]] = []

    for root in roots:
        files = iter_files(root, SCAN_TEXT_EXTENSIONS, ignore=ignore)
        for path in files:
            ext = path.suffix.lower()
            is_markup = ext in markup_exts
            try:
                content = read_utf8_file(path)
            except UnicodeDecodeError as exc:
                if is_markup:
                    raise OSError(f"{path}: {exc}") from exc
                continue
            except OSError as exc:
                raise OSError(f"{path}: {exc}") from exc

            rel = str(path)
            if is_markup:
                content = audit_and_fix_markup_content(
                    path,
                    content,
                    fix=fix,
                    findings=markup_findings,
                    fixed_files=fixed_files,
                )

            for finding in check_bidi_controls(content):
                entry = finding.to_dict()
                entry["file"] = rel
                bidi_findings.append(entry)

    return ProjectScanResult(
        paths=[str(r) for r in roots],
        markup_findings=markup_findings,
        bidi_findings=bidi_findings,
        fixed_files=fixed_files,
    )
