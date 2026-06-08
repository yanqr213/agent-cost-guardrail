"""Command line interface."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Iterable, List, Optional

from . import __version__
from .api import evaluate_files
from .config import load_policy, load_price_catalog
from .errors import GuardrailError
from .policy import EXIT_ERROR
from .reporting import render_json, render_junit, render_markdown


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="agent-cost-guardrail",
        description="Evaluate AI-agent session cost against budget guardrails.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    subparsers = parser.add_subparsers(dest="command")

    evaluate = subparsers.add_parser("evaluate", help="Evaluate transcript or usage files.")
    evaluate.add_argument("inputs", nargs="+", type=Path, help="Session transcript, JSON, JSONL, or ledger files.")
    evaluate.add_argument("--policy", type=Path, help="Budget policy JSON file.")
    evaluate.add_argument("--prices", type=Path, help="Model price catalog JSON file.")
    evaluate.add_argument(
        "--format",
        choices=["json", "markdown", "junit"],
        default="json",
        help="Report format.",
    )
    evaluate.add_argument("--output", type=Path, help="Write the report to a file instead of stdout.")
    evaluate.add_argument(
        "--always-zero",
        action="store_true",
        help="Always exit 0 after producing a report; useful for advisory CI jobs.",
    )
    evaluate.set_defaults(func=_cmd_evaluate)

    validate = subparsers.add_parser("validate-config", help="Validate policy and price files.")
    validate.add_argument("--policy", type=Path, help="Budget policy JSON file.")
    validate.add_argument("--prices", type=Path, help="Model price catalog JSON file.")
    validate.set_defaults(func=_cmd_validate)

    init = subparsers.add_parser("init", help="Write example policy and price files.")
    init.add_argument("--directory", type=Path, default=Path("."), help="Destination directory.")
    init.add_argument("--force", action="store_true", help="Overwrite existing files.")
    init.set_defaults(func=_cmd_init)

    return parser


def main(argv: Optional[Iterable[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    if not hasattr(args, "func"):
        parser.print_help()
        return 0
    try:
        return args.func(args)
    except GuardrailError as exc:
        print(f"agent-cost-guardrail: {exc}", file=sys.stderr)
        return EXIT_ERROR
    except OSError as exc:
        print(f"agent-cost-guardrail: {exc}", file=sys.stderr)
        return EXIT_ERROR


def _cmd_evaluate(args: argparse.Namespace) -> int:
    evaluation = evaluate_files(args.inputs, policy_path=args.policy, prices_path=args.prices)
    if args.format == "json":
        report = render_json(evaluation)
    elif args.format == "junit":
        report = render_junit(evaluation)
    else:
        report = render_markdown(evaluation)
    _write_report(report, args.output)
    return 0 if args.always_zero else evaluation.exit_code


def _cmd_validate(args: argparse.Namespace) -> int:
    if args.policy:
        load_policy(args.policy)
    if args.prices:
        load_price_catalog(args.prices)
    if not args.policy and not args.prices:
        load_policy(None)
        load_price_catalog(None)
    print("configuration ok")
    return 0


def _cmd_init(args: argparse.Namespace) -> int:
    args.directory.mkdir(parents=True, exist_ok=True)
    files = {
        "policy.json": _example_policy(),
        "prices.json": _example_prices(),
    }
    for name, content in files.items():
        target = args.directory / name
        if target.exists() and not args.force:
            raise GuardrailError(f"{target} already exists; pass --force to overwrite")
        target.write_text(content, encoding="utf-8")
    print(f"wrote {len(files)} file(s) to {args.directory}")
    return 0


def _write_report(report: str, output: Optional[Path]) -> None:
    if output is None:
        print(report, end="")
    else:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(report, encoding="utf-8")


def _example_policy() -> str:
    return """{
  "currency": "USD",
  "max_cost": 1.25,
  "soft_limit": 0.8,
  "hard_limit": 1.0,
  "max_total_tokens": 200000,
  "fallback_model": "gpt-4.1-mini",
  "split_task_threshold": 0.9,
  "require_known_prices": true,
  "deny_models": [],
  "tool_call_limits": {
    "web_search": 20,
    "shell": 80
  }
}
"""


def _example_prices() -> str:
    return """{
  "currency": "USD",
  "source": "replace with vendor-approved pricing",
  "updated_at": "2026-06-08",
  "models": {
    "gpt-4.1": {
      "input_per_million": 2.0,
      "output_per_million": 8.0,
      "cached_input_per_million": 0.5
    },
    "gpt-4.1-mini": {
      "input_per_million": 0.4,
      "output_per_million": 1.6,
      "cached_input_per_million": 0.1
    }
  },
  "aliases": {
    "gpt-4.1-2025-04-14": "gpt-4.1"
  }
}
"""
