"""Human-readable recommendation engine."""

from __future__ import annotations

from typing import List, Set

from .models import BudgetPolicy, CostReport, Evaluation, PolicyDecision, Session


def build_recommendations(
    session: Session,
    cost: CostReport,
    policy: BudgetPolicy,
    decisions: List[PolicyDecision],
) -> List[str]:
    recommendations: List[str] = []
    codes: Set[str] = {decision.code for decision in decisions}

    if "hard_budget_exceeded" in codes or "soft_budget_exceeded" in codes:
        fallback = _select_fallback(session, policy)
        if fallback:
            recommendations.append(f"降级模型到 {fallback}，再重跑高成本步骤。")
        recommendations.append("减少上下文窗口：保留任务目标、关键文件和失败日志，移除重复转录。")

    if policy.split_task_threshold is not None and policy.max_cost > 0:
        ratio = cost.total_cost / policy.max_cost
        if ratio >= policy.split_task_threshold:
            recommendations.append("将任务拆成计划、实现、验证三个阶段，并为每个阶段设置独立预算。")

    if "total_tokens_exceeded" in codes or "input_tokens_exceeded" in codes:
        recommendations.append("在进入代理前先摘要历史会话，避免把完整长转录反复注入。")

    if "output_tokens_exceeded" in codes:
        recommendations.append("限制输出格式和最大回复长度，把大型报告改为文件产物。")

    if "tool_call_limit_exceeded" in codes:
        recommendations.append("缓存工具调用结果，或把批量读取合并为一次结构化账本输入。")

    if "missing_prices" in codes:
        recommendations.append("补充价格表中的缺失模型，或在策略中关闭 require_known_prices 用于探索性试跑。")

    if "model_not_allowed" in codes or "model_denied" in codes:
        recommendations.append("调整代理运行配置，使模型选择符合团队 allow/deny 策略。")

    if cost.total_cost == 0 and not cost.missing_prices:
        recommendations.append("本次评估未产生模型费用；确认输入账本确实包含 token 使用量。")

    if not recommendations:
        recommendations.append("本次任务在预算内，可以继续执行；建议保留 JSON 报告用于 CI 审计。")

    return _dedupe(recommendations)


def _select_fallback(session: Session, policy: BudgetPolicy) -> str:
    for usage in session.usage:
        override = policy.model_overrides.get(usage.model)
        if override and override.fallback_model:
            return override.fallback_model
    return policy.fallback_model or ""


def _dedupe(items: List[str]) -> List[str]:
    seen = set()
    output = []
    for item in items:
        if item not in seen:
            output.append(item)
            seen.add(item)
    return output
