"""JSON, Markdown, and JUnit reporting."""

from __future__ import annotations

import json
from dataclasses import asdict
from typing import Any, Dict
from xml.etree import ElementTree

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


def render_step_summary(evaluation: Evaluation) -> str:
    cost = evaluation.cost
    lines = [
        "## Agent Cost Guardrail",
        "",
        f"- Status: **{evaluation.status.upper()}**",
        f"- Exit code: `{evaluation.exit_code}`",
        f"- Session: `{evaluation.session.session_id}`",
        f"- Estimated cost: **{cost.total_cost:.6f} {cost.currency}**",
        f"- Tokens: `{cost.total_tokens()}`",
        "",
        "| Model | Priced as | Cost | Input | Output | Cached | Reasoning |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    if cost.by_model:
        for item in cost.by_model:
            missing = " (missing)" if item.missing_price else ""
            lines.append(
                f"| {item.model}{missing} | {item.priced_as} | {item.total_cost:.6f} | "
                f"{item.input_cost:.6f} | {item.output_cost:.6f} | "
                f"{item.cached_input_cost:.6f} | {item.reasoning_cost:.6f} |"
            )
    else:
        lines.append("| _none_ | - | 0 | 0 | 0 | 0 | 0 |")
    if evaluation.decisions:
        lines.extend(["", "### Decisions", ""])
        for decision in evaluation.decisions[:8]:
            lines.append(f"- **{decision.level.upper()}** `{decision.code}`: {decision.message}")
        if len(evaluation.decisions) > 8:
            lines.append(f"- ... {len(evaluation.decisions) - 8} more decision(s)")
    if evaluation.recommendations:
        lines.extend(["", "### Recommendations", ""])
        for recommendation in evaluation.recommendations[:6]:
            lines.append(f"- {recommendation}")
    return "\n".join(lines) + "\n"


def render_junit(evaluation: Evaluation) -> str:
    decisions = evaluation.decisions
    tests = max(1, len(decisions))
    failures = sum(1 for decision in decisions if decision.level == "hard")
    suite = ElementTree.Element(
        "testsuite",
        {
            "name": "agent-cost-guardrail",
            "tests": str(tests),
            "failures": str(failures),
            "errors": "0",
            "skipped": "0",
        },
    )
    suite.set("status", evaluation.status)
    suite.set("session", evaluation.session.session_id)
    suite.set("cost", f"{evaluation.cost.total_cost:.6f}")
    suite.set("currency", evaluation.cost.currency)

    if not decisions:
        ElementTree.SubElement(
            suite,
            "testcase",
            {
                "classname": "agent-cost-guardrail",
                "name": "policy.pass",
            },
        )
    for decision in decisions:
        testcase = ElementTree.SubElement(
            suite,
            "testcase",
            {
                "classname": "agent-cost-guardrail",
                "name": decision.code,
            },
        )
        body = _decision_text(decision)
        if decision.level == "hard":
            failure = ElementTree.SubElement(
                testcase,
                "failure",
                {
                    "type": decision.level,
                    "message": decision.message,
                },
            )
            failure.text = body
        else:
            system_out = ElementTree.SubElement(testcase, "system-out")
            system_out.text = body
    xml = ElementTree.tostring(suite, encoding="unicode")
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + xml + "\n"


def _decision_text(decision) -> str:
    return json.dumps(
        {
            "code": decision.code,
            "level": decision.level,
            "message": decision.message,
            "details": decision.details,
        },
        ensure_ascii=False,
        sort_keys=True,
    )
