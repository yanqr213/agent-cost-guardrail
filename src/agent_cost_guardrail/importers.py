"""Provider usage import adapters."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional

from .errors import ParseError
from .models import Session, Usage
from .util import as_int, iter_json_lines, read_text


PROVIDERS = ("auto", "openai", "anthropic", "litellm", "codex")


def import_usage_files(paths: Iterable[Path], provider: str = "auto", session_id: Optional[str] = None) -> Session:
    provider = provider.lower()
    if provider not in PROVIDERS:
        raise ParseError(f"unsupported provider import adapter: {provider}")
    normalized_paths = [Path(path) for path in paths]
    if not normalized_paths:
        raise ParseError("at least one usage file is required")
    sessions = [import_usage_file(path, provider=provider) for path in normalized_paths]
    session = _merge_imported_sessions(sessions)
    if session_id:
        session.session_id = session_id
    session.metadata["import_provider"] = provider
    session.metadata["imported_files"] = [str(path) for path in normalized_paths]
    return session


def import_usage_file(path: Path, provider: str = "auto") -> Session:
    text = read_text(path)
    records = _load_records(text, path)
    if provider == "auto":
        provider = _detect_provider(records)
    if provider == "openai":
        return _session_from_openai(records, path)
    if provider == "anthropic":
        return _session_from_anthropic(records, path)
    if provider == "litellm":
        return _session_from_litellm(records, path)
    if provider == "codex":
        return _session_from_codex(records, path)
    raise ParseError(f"unsupported provider import adapter: {provider}")


def session_to_mapping(session: Session) -> Dict[str, Any]:
    return {
        "session_id": session.session_id,
        "user": session.user,
        "team": session.team,
        "task": session.task,
        "transcript": session.transcript,
        "usage": [asdict(item) for item in session.usage],
        "metadata": dict(session.metadata),
    }


def session_to_json(session: Session) -> str:
    return json.dumps(session_to_mapping(session), ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def _load_records(text: str, path: Path) -> List[Mapping[str, Any]]:
    suffix = path.suffix.lower()
    if suffix == ".jsonl":
        records = []
        for item in iter_json_lines(text, str(path)):
            if not isinstance(item, Mapping):
                raise ParseError(f"{path}: JSONL records must be objects")
            records.append(item)
        return records
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ParseError(f"{path}: invalid JSON at line {exc.lineno}, column {exc.colno}") from exc
    if isinstance(payload, list):
        if not all(isinstance(item, Mapping) for item in payload):
            raise ParseError(f"{path}: JSON array records must be objects")
        return list(payload)
    if isinstance(payload, Mapping):
        for key in ("records", "events", "runs", "items", "data"):
            value = payload.get(key)
            if isinstance(value, list) and all(isinstance(item, Mapping) for item in value):
                return list(value)
        return [payload]
    raise ParseError(f"{path}: expected JSON object, JSON array, or JSONL objects")


def _detect_provider(records: List[Mapping[str, Any]]) -> str:
    for record in records:
        keys = set(record)
        event_type = _string(record.get("type") or record.get("event")).lower()
        object_name = _string(record.get("object"))
        request_id = _string(record.get("id"))
        model = _string(record.get("model") or record.get("model_name"))
        if event_type in {"tool", "tool_call", "token_usage"}:
            return "codex"
        if event_type == "usage" and {"session_id", "conversation_id"} & keys:
            return "codex"
        if model.startswith("claude"):
            return "anthropic"
        if object_name.startswith("chat.completion") or request_id.startswith(("chatcmpl-", "resp_")):
            return "openai"
        if "response" in record and isinstance(record.get("response"), Mapping):
            nested = record["response"]
            if isinstance(nested, Mapping) and "usage" in nested:
                return "openai"
        if "usage" in record and isinstance(record.get("usage"), Mapping):
            usage = record["usage"]
            if any(key in usage for key in ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")):
                if any(key in usage for key in ("cache_read_input_tokens", "cache_creation_input_tokens")):
                    return "anthropic"
                return "openai"
        if "litellm" in keys or "response_cost" in keys or "custom_llm_provider" in keys or "/" in model:
            return "litellm"
        if {"prompt_tokens", "completion_tokens"} & keys:
            return "openai"
        if {"token_usage", "tool_calls"} & keys or "turns" in keys:
            return "codex"
    return "openai"


def _session_from_openai(records: List[Mapping[str, Any]], path: Path) -> Session:
    usage: List[Usage] = []
    transcript: List[str] = []
    session_id = path.stem
    for record in records:
        source = record.get("response") if isinstance(record.get("response"), Mapping) else record
        data = source.get("usage") if isinstance(source.get("usage"), Mapping) else source
        model = _string(source.get("model") or record.get("model") or data.get("model") or "unknown")
        usage.append(
            Usage(
                model=model,
                input_tokens=_token(data, "input_tokens", "prompt_tokens"),
                output_tokens=_token(data, "output_tokens", "completion_tokens"),
                cached_input_tokens=_token(data, "cached_input_tokens", "cached_tokens"),
                reasoning_tokens=_nested_token(data, ("output_tokens_details", "reasoning_tokens"), ("completion_tokens_details", "reasoning_tokens")),
                tool_calls=_tool_counts(record, source),
            )
        )
        session_id = _string(record.get("session_id") or record.get("id") or source.get("id") or session_id)
        transcript.extend(_messages(record))
    return Session(session_id=session_id, transcript="\n".join(transcript), usage=usage, metadata={"source": str(path), "provider": "openai"})


def _session_from_anthropic(records: List[Mapping[str, Any]], path: Path) -> Session:
    usage: List[Usage] = []
    transcript: List[str] = []
    session_id = path.stem
    for record in records:
        data = record.get("usage") if isinstance(record.get("usage"), Mapping) else record
        model = _string(record.get("model") or data.get("model") or "unknown")
        usage.append(
            Usage(
                model=model,
                input_tokens=_token(data, "input_tokens", "cache_creation_input_tokens"),
                output_tokens=_token(data, "output_tokens"),
                cached_input_tokens=_token(data, "cache_read_input_tokens"),
                reasoning_tokens=_token(data, "thinking_tokens", "reasoning_tokens"),
                tool_calls=_tool_counts(record, data),
            )
        )
        session_id = _string(record.get("session_id") or record.get("id") or session_id)
        transcript.extend(_messages(record))
    return Session(session_id=session_id, transcript="\n".join(transcript), usage=usage, metadata={"source": str(path), "provider": "anthropic"})


def _session_from_litellm(records: List[Mapping[str, Any]], path: Path) -> Session:
    usage: List[Usage] = []
    transcript: List[str] = []
    session_id = path.stem
    for record in records:
        data = record.get("usage") if isinstance(record.get("usage"), Mapping) else record
        model = _string(record.get("model") or record.get("model_name") or data.get("model") or "unknown")
        usage.append(
            Usage(
                model=model,
                input_tokens=_token(data, "prompt_tokens", "input_tokens"),
                output_tokens=_token(data, "completion_tokens", "output_tokens"),
                cached_input_tokens=_nested_token(data, ("prompt_tokens_details", "cached_tokens")) + _token(data, "cached_tokens"),
                reasoning_tokens=_nested_token(data, ("completion_tokens_details", "reasoning_tokens")) + _token(data, "reasoning_tokens"),
                tool_calls=_tool_counts(record, data),
            )
        )
        session_id = _string(record.get("session_id") or record.get("request_id") or record.get("id") or session_id)
        transcript.extend(_messages(record))
    return Session(session_id=session_id, transcript="\n".join(transcript), usage=usage, metadata={"source": str(path), "provider": "litellm"})


def _session_from_codex(records: List[Mapping[str, Any]], path: Path) -> Session:
    usage: List[Usage] = []
    transcript: List[str] = []
    tool_counts: Dict[str, int] = {}
    session_id = path.stem
    for record in records:
        session_id = _string(record.get("session_id") or record.get("conversation_id") or record.get("id") or session_id)
        data = record.get("usage") or record.get("token_usage") or record
        if isinstance(data, Mapping) and (record.get("model") or data.get("model") or any(key in data for key in ("input_tokens", "prompt_tokens", "output_tokens", "completion_tokens"))):
            usage.append(
                Usage(
                    model=_string(record.get("model") or data.get("model") or "unknown"),
                    input_tokens=_token(data, "input_tokens", "prompt_tokens"),
                    output_tokens=_token(data, "output_tokens", "completion_tokens"),
                    cached_input_tokens=_token(data, "cached_input_tokens", "cached_tokens"),
                    reasoning_tokens=_token(data, "reasoning_tokens", "thinking_tokens"),
                )
            )
        for name, count in _tool_counts(record, data if isinstance(data, Mapping) else {}).items():
            tool_counts[name] = tool_counts.get(name, 0) + count
        transcript.extend(_messages(record))
    if tool_counts:
        if usage:
            usage[-1].tool_calls.update({name: usage[-1].tool_calls.get(name, 0) + count for name, count in tool_counts.items()})
        else:
            usage.append(Usage(model="unknown", tool_calls=tool_counts))
    return Session(session_id=session_id, transcript="\n".join(transcript), usage=usage, metadata={"source": str(path), "provider": "codex"})


def _merge_imported_sessions(sessions: List[Session]) -> Session:
    if len(sessions) == 1:
        return sessions[0]
    merged = Session(
        session_id="+".join(item.session_id for item in sessions),
        transcript="\n\n".join(item.transcript for item in sessions if item.transcript),
        usage=[],
        metadata={"merged_imports": [item.metadata for item in sessions]},
    )
    for session in sessions:
        merged.usage.extend(session.usage)
    return merged


def _tool_counts(*sources: Any) -> Dict[str, int]:
    counts: Dict[str, int] = {}
    seen_sources = set()
    for source in sources:
        if not isinstance(source, Mapping):
            continue
        source_id = id(source)
        if source_id in seen_sources:
            continue
        seen_sources.add(source_id)
        raw = source.get("tool_calls") or source.get("tools")
        if isinstance(raw, Mapping):
            for name, count in raw.items():
                counts[str(name)] = counts.get(str(name), 0) + as_int(count, f"tool_calls.{name}")
        elif isinstance(raw, list):
            for item in raw:
                if isinstance(item, str):
                    counts[item] = counts.get(item, 0) + 1
                elif isinstance(item, Mapping):
                    name = item.get("name") or item.get("tool") or item.get("tool_name")
                    if name:
                        counts[str(name)] = counts.get(str(name), 0) + as_int(item.get("count") or item.get("calls") or 1, f"tool_calls.{name}")
        tool = source.get("tool") or source.get("tool_name")
        if isinstance(tool, str):
            counts[tool] = counts.get(tool, 0) + 1
    return counts


def _messages(record: Mapping[str, Any]) -> List[str]:
    output: List[str] = []
    for key in ("message", "content", "text", "prompt"):
        value = record.get(key)
        if isinstance(value, str):
            output.append(value)
    return output


def _token(data: Mapping[str, Any], *names: str) -> int:
    total = 0
    for name in names:
        if name in data and data[name] is not None:
            total += as_int(data[name], name)
    return total


def _nested_token(data: Mapping[str, Any], *paths: tuple[str, str]) -> int:
    total = 0
    for outer, inner in paths:
        nested = data.get(outer)
        if isinstance(nested, Mapping) and nested.get(inner) is not None:
            total += as_int(nested[inner], f"{outer}.{inner}")
    return total


def _string(value: Any) -> str:
    if value in (None, ""):
        return "unknown"
    return str(value)
