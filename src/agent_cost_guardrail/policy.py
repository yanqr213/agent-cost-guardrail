"""Policy evaluation."""

from __future__ import annotations

from typing import Dict, Iterable, List, Tuple

from .models import BudgetPolicy, CostReport, ModelCost, PolicyDecision, Session


STATUS_PASS = "pass"
STATUS_WARN = "warn"
STATUS_BLOCK = "block"

EXIT_OK = 0
EXIT_WARN = 1
EXIT_BLOCK = 2
EXIT_ERROR = 3


def evaluate_policy(session: Session, cost: CostReport, policy: BudgetPolicy) -> Tuple[str, int, List[PolicyDecision]]:
    decisions: List[PolicyDecision] = []

    _check_currency(cost, policy, decisions)
    _check_cost_thresholds(cost, policy, decisions)
    _check_model_thresholds(cost.by_model, policy, decisions)
    _check_token_thresholds(cost, policy, decisions)
    _check_model_allow_deny(session, policy, decisions)
    _check_tool_limits(cost, policy, decisions)
    _check_missing_prices(cost, policy, decisions)

    if any(decision.level == "hard" for decision in decisions):
        return STATUS_BLOCK, EXIT_BLOCK, decisions
    if any(decision.level == "soft" for decision in decisions):
        return STATUS_WARN, EXIT_WARN, decisions
    return STATUS_PASS, EXIT_OK, decisions


def _check_currency(cost: CostReport, policy: BudgetPolicy, decisions: List[PolicyDecision]) -> None:
    if cost.currency != policy.currency:
        decisions.append(
            PolicyDecision(
                code="currency_mismatch",
                level="hard",
                message=f"Cost currency {cost.currency} does not match policy currency {policy.currency}.",
                details={"cost_currency": cost.currency, "policy_currency": policy.currency},
            )
        )


def _check_cost_thresholds(cost: CostReport, policy: BudgetPolicy, decisions: List[PolicyDecision]) -> None:
    soft_amount = policy.max_cost * policy.soft_limit
    hard_amount = policy.max_cost * policy.hard_limit
    if cost.total_cost >= hard_amount:
        decisions.append(
            PolicyDecision(
                code="hard_budget_exceeded",
                level="hard",
                message=f"Estimated cost {cost.total_cost:.6f} {cost.currency} reaches hard budget {hard_amount:.6f}.",
                details={"total_cost": cost.total_cost, "hard_budget": hard_amount},
            )
        )
    elif cost.total_cost >= soft_amount:
        decisions.append(
            PolicyDecision(
                code="soft_budget_exceeded",
                level="soft",
                message=f"Estimated cost {cost.total_cost:.6f} {cost.currency} reaches soft budget {soft_amount:.6f}.",
                details={"total_cost": cost.total_cost, "soft_budget": soft_amount},
            )
        )


def _check_model_thresholds(costs: Iterable[ModelCost], policy: BudgetPolicy, decisions: List[PolicyDecision]) -> None:
    for item in costs:
        override = policy.model_overrides.get(item.model) or policy.model_overrides.get(item.priced_as)
        if not override:
            continue
        max_cost = override.max_cost if override.max_cost is not None else policy.max_cost
        soft_limit = override.soft_limit if override.soft_limit is not None else policy.soft_limit
        hard_limit = override.hard_limit if override.hard_limit is not None else policy.hard_limit
        hard_amount = max_cost * hard_limit
        soft_amount = max_cost * soft_limit
        if item.total_cost >= hard_amount:
            decisions.append(
                PolicyDecision(
                    code="model_hard_budget_exceeded",
                    level="hard",
                    message=f"Model {item.model} cost {item.total_cost:.6f} exceeds model hard budget {hard_amount:.6f}.",
                    details={"model": item.model, "total_cost": item.total_cost, "hard_budget": hard_amount},
                )
            )
        elif item.total_cost >= soft_amount:
            decisions.append(
                PolicyDecision(
                    code="model_soft_budget_exceeded",
                    level="soft",
                    message=f"Model {item.model} cost {item.total_cost:.6f} exceeds model soft budget {soft_amount:.6f}.",
                    details={"model": item.model, "total_cost": item.total_cost, "soft_budget": soft_amount},
                )
            )


def _check_token_thresholds(cost: CostReport, policy: BudgetPolicy, decisions: List[PolicyDecision]) -> None:
    token_checks = [
        ("input_tokens_exceeded", "input", cost.total_input_tokens, policy.max_input_tokens),
        ("output_tokens_exceeded", "output", cost.total_output_tokens, policy.max_output_tokens),
        ("total_tokens_exceeded", "total", cost.total_tokens(), policy.max_total_tokens),
    ]
    for code, label, actual, limit in token_checks:
        if limit is not None and actual > limit:
            decisions.append(
                PolicyDecision(
                    code=code,
                    level="hard",
                    message=f"{label.title()} tokens {actual} exceed limit {limit}.",
                    details={"actual": actual, "limit": limit},
                )
            )


def _check_model_allow_deny(session: Session, policy: BudgetPolicy, decisions: List[PolicyDecision]) -> None:
    models = set(session.usage_by_model())
    if policy.allow_models:
        denied = sorted(model for model in models if model not in set(policy.allow_models))
        for model in denied:
            decisions.append(
                PolicyDecision(
                    code="model_not_allowed",
                    level="hard",
                    message=f"Model {model} is not in the allow list.",
                    details={"model": model, "allow_models": policy.allow_models},
                )
            )
    for model in sorted(models.intersection(policy.deny_models)):
        decisions.append(
            PolicyDecision(
                code="model_denied",
                level="hard",
                message=f"Model {model} is denied by policy.",
                details={"model": model},
            )
        )


def _check_tool_limits(cost: CostReport, policy: BudgetPolicy, decisions: List[PolicyDecision]) -> None:
    for tool, limit in policy.tool_call_limits.items():
        actual = cost.tool_calls.get(tool, 0)
        if actual > limit:
            decisions.append(
                PolicyDecision(
                    code="tool_call_limit_exceeded",
                    level="hard",
                    message=f"Tool {tool} calls {actual} exceed limit {limit}.",
                    details={"tool": tool, "actual": actual, "limit": limit},
                )
            )


def _check_missing_prices(cost: CostReport, policy: BudgetPolicy, decisions: List[PolicyDecision]) -> None:
    if cost.missing_prices:
        level = "hard" if policy.require_known_prices else "soft"
        decisions.append(
            PolicyDecision(
                code="missing_prices",
                level=level,
                message=f"Missing prices for model(s): {', '.join(cost.missing_prices)}.",
                details={"models": cost.missing_prices},
            )
        )
