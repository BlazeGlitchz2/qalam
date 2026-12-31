"""Configuration discovery, validation, and resolution for ``qalam``."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, cast

from .normalize import DigitStyle

CONFIG_FILENAME = ".qalam.json"
FailOnMode = Literal["any", "error"]

_VALID_DIGITS: frozenset[str] = frozenset({"keep", "western", "eastern", "extended"})
_VALID_FAIL_ON: frozenset[str] = frozenset({"any", "error"})
VALID_CONFIG_KEYS: frozenset[str] = frozenset(
    {
        "ignore",
        "scan_paths",
        "default_lang",
        "digits",
        "fail_on",
        "fsi",
        "no_token_check",
    }
)


class ConfigError(ValueError):
    """Raised when a ``qalam`` configuration file cannot be loaded or fails validation."""


@dataclass(frozen=True)
class QalamConfig:
    """Resolved project configuration for CLI runs."""

    ignore: tuple[str, ...] = ()
    scan_paths: tuple[str, ...] = ()
    default_lang: str | None = None
    digits: DigitStyle | None = None
    fail_on: FailOnMode = "any"
    fsi: bool | None = None
    no_token_check: bool | None = None
    source_path: Path | None = None


def _parse_str_tuple(data: dict[str, Any], key: str, path: Path) -> tuple[str, ...]:
    if key not in data:
        return ()
    value = data[key]
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ConfigError(f"{path}: '{key}' must be a JSON array of strings")
    cleaned = [item.strip() for item in value if item.strip()]
    return tuple(cleaned)


def _parse_optional_str(data: dict[str, Any], key: str, path: Path) -> str | None:
    if key not in data or data[key] is None:
        return None
    value = data[key]
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"{path}: '{key}' must be a non-empty string")
    return value.strip()


def _parse_optional_bool(data: dict[str, Any], key: str, path: Path) -> bool | None:
    if key not in data or data[key] is None:
        return None
    value = data[key]
    if not isinstance(value, bool):
        raise ConfigError(f"{path}: '{key}' must be a boolean")
    return value


def discover_config_path(start: Path | None = None) -> Path | None:
    """Locate the nearest ``.qalam.json`` walking upward from ``start`` (stopping at ``.git``)."""
    current = (start or Path.cwd()).resolve()
    if current.is_file():
        current = current.parent

    for directory in (current, *current.parents):
        candidate = directory / CONFIG_FILENAME
        if candidate.is_file():
            return candidate
        if (directory / ".git").exists():
            break
    return None


def load_config(path: Path) -> QalamConfig:
    """Load and validate a ``.qalam.json`` configuration file."""
    if not path.exists():
        raise ConfigError(f"config file not found: {path}")
    if not path.is_file():
        raise ConfigError(f"config path is not a file: {path}")

    try:
        raw_text = path.read_text(encoding="utf-8")
        raw_data = json.loads(raw_text)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ConfigError(f"invalid config file {path}: {exc}") from exc

    if not isinstance(raw_data, dict):
        raise ConfigError(f"config file must contain a JSON object: {path}")

    unknown = sorted(set(raw_data) - VALID_CONFIG_KEYS)
    if unknown:
        allowed = ", ".join(sorted(VALID_CONFIG_KEYS))
        raise ConfigError(
            f"{path}: unknown config key(s) {', '.join(unknown)} (valid keys: {allowed})"
        )

    digits_raw = _parse_optional_str(raw_data, "digits", path)
    if digits_raw is not None and digits_raw not in _VALID_DIGITS:
        raise ConfigError(
            f"{path}: 'digits' must be one of {sorted(_VALID_DIGITS)}, got {digits_raw!r}"
        )

    fail_on_raw = _parse_optional_str(raw_data, "fail_on", path)
    if fail_on_raw is not None and fail_on_raw not in _VALID_FAIL_ON:
        raise ConfigError(
            f"{path}: 'fail_on' must be one of {sorted(_VALID_FAIL_ON)}, got {fail_on_raw!r}"
        )

    return QalamConfig(
        ignore=_parse_str_tuple(raw_data, "ignore", path),
        scan_paths=_parse_str_tuple(raw_data, "scan_paths", path),
        default_lang=_parse_optional_str(raw_data, "default_lang", path),
        digits=cast(DigitStyle | None, digits_raw),
        fail_on=cast(FailOnMode, fail_on_raw or "any"),
        fsi=_parse_optional_bool(raw_data, "fsi", path),
        no_token_check=_parse_optional_bool(raw_data, "no_token_check", path),
        source_path=path.resolve(),
    )


def resolve_config(
    config_path: str | Path | None = None,
    *,
    no_config: bool = False,
    start: Path | None = None,
) -> QalamConfig:
    """Resolve configuration from explicit path, auto-discovery, or defaults."""
    if no_config and config_path is not None:
        raise ConfigError("--config and --no-config cannot be used together")
    if no_config:
        return QalamConfig()
    if config_path is not None:
        return load_config(Path(config_path))
    discovered = discover_config_path(start)
    if discovered is None:
        return QalamConfig()
    return load_config(discovered)


def merge_ignore_patterns(
    config: QalamConfig,
    cli_patterns: Sequence[str] | None,
) -> tuple[str, ...]:
    """Merge config and CLI ignore patterns while preserving order and uniqueness."""
    merged: list[str] = []
    seen: set[str] = set()
    for source in (config.ignore, cli_patterns or ()):
        for raw in source:
            pattern = raw.strip()
            if pattern and pattern not in seen:
                seen.add(pattern)
                merged.append(pattern)
    return tuple(merged)
