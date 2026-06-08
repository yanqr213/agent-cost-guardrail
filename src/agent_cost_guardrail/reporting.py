"""JSON and Markdown reporting."""

from __future__ import annotations

import json
from dataclasses import asdict
from typing import Any, Dict

from .models import Evaluation


def evaluation_to_dict(evaluation: Evaluation) -> Dict[str, Any]:
    data = asdict(evaluation)
    # Full transcript can be huge and may contain sensitive source text. Keep a
    # bounded preview in reports while retaining token/cost accounting.
    transcript = evaluation.session.transcript or ""
    data["session"]["transcript_preview"] = transcript[:500]
    data["session"].pop("transcript", None)
    return data


def render_json(evaluation: Evaluation, pretty: bool = True) -> str:
    kwargs = {"ensure_ascii": False}
    if pretty:
        kwargs.update({"indent": 2, "sort_keys": True})
    return json.dumps(evaluation_to_dict(evaluation), **kwargs)


def render_markdown(evaluation: Evaluation) -> str:
    cost = evaluation.cost
    lines = [
        "# Agent Cost Guardrail Report",
        "",
        f"- Status: **{evaluation.status.upper()}**",
        f"- Exit code: `{evaluation.exit_code}`",
        f"- Session: `{evaluation.session.session_id}`",
        f"- Currency: `{cost.currency}`",
        f"- Estimated cost: **{cost.total_cost:.6f} {cost.currency}**",
        f"- Tokens: input `{cost.total_input_tokens}`, output `{cost.total_output_tokens}`, cached `{cost.total_cached_input_tokens}`, reasoning `{cost.total_reasoning_tokens}`",
        "",
        "## Cost by model",
        "",
        "| Model | Priced as | Input | Output | Cached | Reasoning | Tools | Total |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    if cost.by_model:
        for item in cost.by_model:
            missing = " (missing price)" if item.missing_price else ""
            lines.append(
                f"| {item.model}{missing} | {item.priced_as} | "
                f"{item.input_cost:.6f} | {item.output_cost:.6f} | "
                f"{item.cached_input_cost:.6f} | {item.reasoning_cost:.6f} | "
                f"{item.tool_cost:.6f} | {item.total_cost:.6f} |"
            )
    else:
        lines.append("| _none_ | - | 0 | 0 | 0 | 0 | 0 | 0 |")

    lines.extend(["", "## Policy decisions", ""])
    if evaluation.decisions:
        for decision in evaluation.decisions:
            lines.append(f"- **{decision.level.upper()}** `{decision.code}`: {decision.message}")
    else:
        lines.append("- No policy violations.")

    lines.extend(["", "## Recommendations", ""])
    for recommendation in evaluation.recommendations:
        lines.append(f"- {recommendation}")

    if cost.tool_calls:
        lines.extend(["", "## Tool calls", ""])
        for name, count in sorted(cost.tool_calls.items()):
            lines.append(f"- `{name}`: {count}")

    return "\n".join(lines) + "\n"
