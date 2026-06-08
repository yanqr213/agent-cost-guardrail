"""Public Python API."""

from __future__ import annotations

from pathlib import Path
from typing import Iterable, Optional

from .config import load_policy, load_price_catalog
from .costing import estimate_cost
from .models import BudgetPolicy, Evaluation, PriceCatalog, Session
from .parsers import merge_sessions, parse_session_file
from .policy import evaluate_policy
from .recommendations import build_recommendations


def evaluate_session(
    session: Session,
    policy: Optional[BudgetPolicy] = None,
    prices: Optional[PriceCatalog] = None,
) -> Evaluation:
    """Evaluate a normalized session against pricing and budget policy."""

    effective_policy = policy or BudgetPolicy()
    effective_prices = prices or load_price_catalog()
    cost = estimate_cost(
        session,
        effective_prices,
        require_known_prices=effective_policy.require_known_prices,
    )
    status, exit_code, decisions = evaluate_policy(session, cost, effective_policy)
    recommendations = build_recommendations(session, cost, effective_policy, decisions)
    return Evaluation(
        status=status,
        exit_code=exit_code,
        session=session,
        cost=cost,
        policy=effective_policy,
        decisions=decisions,
        recommendations=recommendations,
    )


def evaluate_files(
    session_paths: Iterable[Path],
    policy_path: Optional[Path] = None,
    prices_path: Optional[Path] = None,
) -> Evaluation:
    """Parse one or more files and evaluate the merged session."""

    sessions = [parse_session_file(Path(path)) for path in session_paths]
    session = merge_sessions(sessions)
    policy = load_policy(policy_path)
    prices = load_price_catalog(prices_path)
    return evaluate_session(session, policy=policy, prices=prices)
