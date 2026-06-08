"""Input parsers for transcripts and usage ledgers."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional

from .errors import ConfigError, ParseError
from .models import Session, Usage
from .util import as_int, ensure_mapping, iter_json_lines, read_text


_TOKEN_PATTERNS = {
    "input_tokens": re.compile(r"^\s*(?:input|prompt)[_\s-]*tokens?\s*[:=]\s*(\d+)", re.I | re.M),
    "output_tokens": re.compile(r"^\s*(?:output|completion)[_\s-]*tokens?\s*[:=]\s*(\d+)", re.I | re.M),
    "cached_input_tokens": re.compile(r"^\s*cached[_\s-]*(?:input[_\s-]*)?tokens?\s*[:=]\s*(\d+)", re.I | re.M),
    "reasoning_tokens": re.compile(r"^\s*reasoning[_\s-]*tokens?\s*[:=]\s*(\d+)", re.I | re.M),
}
_MODEL_PATTERN = re.compile(r"\bmodel\s*[:=]\s*([A-Za-z0-9_.:/@+\-]+)", re.I)
_TOOL_PATTERN = re.compile(r"(?:tool|tool_call|tool-call)\s*[:=]\s*([A-Za-z0-9_.:/@+\-]+)", re.I)


def _first_present(mapping: Mapping[str, Any], names: Iterable[str]) -> Any:
    for name in names:
        if name in mapping:
            return mapping[name]
    return None


def usage_from_mapping(data: Mapping[str, Any], context: str = "usage") -> Usage:
    model = _first_present(data, ["model", "model_name", "name"])
    if not isinstance(model, str) or not model:
        raise ConfigError(f"{context}.model must be a non-empty string")

    raw_tools = _first_present(data, ["tool_calls", "tools"])
    tool_calls: Dict[str, int] = {}
    if isinstance(raw_tools, Mapping):
        for name, count in raw_tools.items():
            tool_calls[str(name)] = as_int(count, f"{context}.tool_calls.{name}")
    elif isinstance(raw_tools, list):
        for item in raw_tools:
            if isinstance(item, str):
                tool_calls[item] = tool_calls.get(item, 0) + 1
            elif isinstance(item, Mapping):
                tool_name = _first_present(item, ["name", "tool", "tool_name"])
                if not isinstance(tool_name, str) or not tool_name:
                    raise ConfigError(f"{context}.tool_calls[] requires a tool name")
                count = as_int(_first_present(item, ["count", "calls"]) or 1, f"{context}.tool_calls.{tool_name}")
                tool_calls[tool_name] = tool_calls.get(tool_name, 0) + count
            else:
                raise ConfigError(f"{context}.tool_calls must contain strings or objects")
    elif raw_tools is not None:
        raise ConfigError(f"{context}.tool_calls must be an object or list")

    return Usage(
        model=model,
        input_tokens=as_int(
            _first_present(data, ["input_tokens", "prompt_tokens", "tokens_in"]),
            f"{context}.input_tokens",
        ),
        output_tokens=as_int(
            _first_present(data, ["output_tokens", "completion_tokens", "tokens_out"]),
            f"{context}.output_tokens",
        ),
        cached_input_tokens=as_int(
            _first_present(data, ["cached_input_tokens", "cached_tokens"]),
            f"{context}.cached_input_tokens",
        ),
        reasoning_tokens=as_int(
            _first_present(data, ["reasoning_tokens", "thinking_tokens"]),
            f"{context}.reasoning_tokens",
        ),
        tool_calls=tool_calls,
    )


def session_from_mapping(data: Mapping[str, Any], context: str = "session") -> Session:
    data = ensure_mapping(data, context)
    raw_usage = _first_present(data, ["usage", "usages", "ledger", "entries"])
    usages: List[Usage] = []

    if isinstance(raw_usage, Mapping):
        usages.append(usage_from_mapping(raw_usage, f"{context}.usage"))
    elif isinstance(raw_usage, list):
        for index, item in enumerate(raw_usage):
            usages.append(usage_from_mapping(ensure_mapping(item, f"{context}.usage[{index}]"), f"{context}.usage[{index}]"))
    elif raw_usage is None:
        maybe_model = _first_present(data, ["model", "model_name"])
        if maybe_model:
            usages.append(usage_from_mapping(data, context))
    else:
        raise ConfigError(f"{context}.usage must be an object or list")

    transcript = _first_present(data, ["transcript", "text", "content"]) or ""
    if isinstance(transcript, list):
        transcript = "\n".join(str(item) for item in transcript)
    elif not isinstance(transcript, str):
        transcript = str(transcript)

    metadata = data.get("metadata", {})
    if metadata is None:
        metadata = {}
    if not isinstance(metadata, Mapping):
        raise ConfigError(f"{context}.metadata must be an object")

    return Session(
        session_id=str(_first_present(data, ["session_id", "id", "conversation_id"]) or "unknown"),
        user=_optional_string(_first_present(data, ["user", "user_id", "actor"])),
        team=_optional_string(_first_present(data, ["team", "team_id", "workspace"])),
        task=_optional_string(_first_present(data, ["task", "title", "goal"])),
        transcript=transcript,
        usage=usages,
        metadata=dict(metadata),
    )


def _optional_string(value: Any) -> Optional[str]:
    if value is None:
        return None
    return str(value)


def parse_session_file(path: Path) -> Session:
    text = read_text(path)
    suffix = path.suffix.lower()
    if suffix in {".json", ".ledger"}:
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ParseError(f"{path}: invalid JSON at line {exc.lineno}, column {exc.colno}") from exc
        try:
            return session_from_mapping(payload, str(path))
        except ConfigError as exc:
            raise ParseError(str(exc)) from exc
    if suffix == ".jsonl":
        return parse_jsonl_session(text, str(path))
    return parse_text_transcript(text, str(path))


def parse_jsonl_session(text: str, context: str = "jsonl") -> Session:
    session = Session(session_id="jsonl")
    transcript_parts: List[str] = []
    for item in iter_json_lines(text, context):
        if not isinstance(item, Mapping):
            raise ParseError(f"{context}: each JSONL line must be an object")
        event_type = str(item.get("type", item.get("event", ""))).lower()
        if event_type in {"usage", "token_usage", "ledger"} or "model" in item:
            try:
                session.usage.append(usage_from_mapping(item, f"{context}.usage"))
            except ConfigError as exc:
                raise ParseError(str(exc)) from exc
        if "session_id" in item:
            session.session_id = str(item["session_id"])
        if "team" in item:
            session.team = str(item["team"])
        if "task" in item:
            session.task = str(item["task"])
        message = _first_present(item, ["message", "content", "text"])
        if isinstance(message, str):
            transcript_parts.append(message)
        tool_name = _first_present(item, ["tool", "tool_name"])
        if isinstance(tool_name, str):
            _add_tool_to_last_usage(session, tool_name)
    session.transcript = "\n".join(transcript_parts)
    return session


def _add_tool_to_last_usage(session: Session, tool_name: str) -> None:
    if not session.usage:
        session.usage.append(Usage(model="unknown", tool_calls={tool_name: 1}))
    else:
        last = session.usage[-1]
        last.tool_calls[tool_name] = last.tool_calls.get(tool_name, 0) + 1


def parse_text_transcript(text: str, context: str = "transcript") -> Session:
    model = "unknown"
    model_match = _MODEL_PATTERN.search(text)
    if model_match:
        model = model_match.group(1)

    usage_values = {name: 0 for name in _TOKEN_PATTERNS}
    for name, pattern in _TOKEN_PATTERNS.items():
        usage_values[name] = sum(int(match.group(1)) for match in pattern.finditer(text))

    tool_calls: Dict[str, int] = {}
    for match in _TOOL_PATTERN.finditer(text):
        tool_name = match.group(1)
        tool_calls[tool_name] = tool_calls.get(tool_name, 0) + 1

    session_id = "transcript"
    id_match = re.search(r"(?:session|conversation)[_\s-]*id\s*[:=]\s*([A-Za-z0-9_.:/@+\-]+)", text, re.I)
    if id_match:
        session_id = id_match.group(1)

    usage = []
    if any(usage_values.values()) or tool_calls or model != "unknown":
        usage.append(
            Usage(
                model=model,
                input_tokens=usage_values["input_tokens"],
                output_tokens=usage_values["output_tokens"],
                cached_input_tokens=usage_values["cached_input_tokens"],
                reasoning_tokens=usage_values["reasoning_tokens"],
                tool_calls=tool_calls,
            )
        )

    return Session(session_id=session_id, transcript=text, usage=usage, metadata={"source": context})


def merge_sessions(sessions: Iterable[Session]) -> Session:
    sessions = list(sessions)
    if not sessions:
        return Session()
    if len(sessions) == 1:
        return sessions[0]

    merged = Session(
        session_id="+".join(session.session_id for session in sessions),
        user=next((session.user for session in sessions if session.user), None),
        team=next((session.team for session in sessions if session.team), None),
        task=next((session.task for session in sessions if session.task), None),
        transcript="\n\n".join(session.transcript for session in sessions if session.transcript),
        metadata={"merged_sessions": [session.session_id for session in sessions]},
    )
    for session in sessions:
        merged.usage.extend(session.usage)
    return merged
