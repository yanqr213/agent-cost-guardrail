"""Small utility helpers."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, Iterable, Mapping

from .errors import ConfigError, ParseError


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise ParseError(f"{path}: expected UTF-8 text") from exc
    except OSError as exc:
        raise ParseError(f"{path}: {exc}") from exc


def load_json_file(path: Path) -> Any:
    text = read_text(path)
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise ParseError(f"{path}: invalid JSON at line {exc.lineno}, column {exc.colno}") from exc


def ensure_mapping(value: Any, context: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ConfigError(f"{context} must be an object")
    return value


def as_int(value: Any, context: str, default: int = 0) -> int:
    if value is None:
        return default
    if isinstance(value, bool):
        raise ConfigError(f"{context} must be an integer")
    if isinstance(value, int):
        if value < 0:
            raise ConfigError(f"{context} must be >= 0")
        return value
    if isinstance(value, float) and value.is_integer():
        if value < 0:
            raise ConfigError(f"{context} must be >= 0")
        return int(value)
    if isinstance(value, str) and re.fullmatch(r"\d+", value.strip()):
        return int(value)
    raise ConfigError(f"{context} must be an integer")


def as_optional_int(value: Any, context: str) -> int:
    if value is None:
        return None  # type: ignore[return-value]
    return as_int(value, context)


def as_float(value: Any, context: str, default: float = 0.0) -> float:
    if value is None:
        return default
    if isinstance(value, bool):
        raise ConfigError(f"{context} must be a number")
    if isinstance(value, (int, float)):
        number = float(value)
    elif isinstance(value, str):
        try:
            number = float(value)
        except ValueError as exc:
            raise ConfigError(f"{context} must be a number") from exc
    else:
        raise ConfigError(f"{context} must be a number")
    if number < 0:
        raise ConfigError(f"{context} must be >= 0")
    return number


def as_optional_float(value: Any, context: str) -> float:
    if value is None:
        return None  # type: ignore[return-value]
    return as_float(value, context)


def as_bool(value: Any, context: str, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"true", "1", "yes", "y", "on"}:
            return True
        if lowered in {"false", "0", "no", "n", "off"}:
            return False
    raise ConfigError(f"{context} must be a boolean")


def list_of_strings(value: Any, context: str) -> list:
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ConfigError(f"{context} must be a list of strings")
    return list(value)


def merge_dict_counts(target: Dict[str, int], source: Mapping[str, int]) -> None:
    for key, value in source.items():
        target[key] = target.get(key, 0) + int(value)


def iter_json_lines(text: str, context: str) -> Iterable[Any]:
    for lineno, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line:
            continue
        try:
            yield json.loads(line)
        except json.JSONDecodeError as exc:
            raise ParseError(f"{context}: invalid JSONL at line {lineno}") from exc


def round_money(value: float) -> float:
    return round(value + 1e-12, 6)
