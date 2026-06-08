"""Core data models.

The project intentionally uses dataclasses instead of third-party validation
libraries so the package stays installable in restricted automation runners.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class Usage:
    """Token and tool usage for one model."""

    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    cached_input_tokens: int = 0
    reasoning_tokens: int = 0
    tool_calls: Dict[str, int] = field(default_factory=dict)

    def total_tokens(self) -> int:
        return (
            self.input_tokens
            + self.output_tokens
            + self.cached_input_tokens
            + self.reasoning_tokens
        )

    def merge(self, other: "Usage") -> None:
        if self.model != other.model:
            raise ValueError("cannot merge usage for different models")
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens
        self.cached_input_tokens += other.cached_input_tokens
        self.reasoning_tokens += other.reasoning_tokens
        for name, count in other.tool_calls.items():
            self.tool_calls[name] = self.tool_calls.get(name, 0) + count


@dataclass
class Session:
    """A normalized AI-agent session."""

    session_id: str = "unknown"
    user: Optional[str] = None
    team: Optional[str] = None
    task: Optional[str] = None
    transcript: str = ""
    usage: List[Usage] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def usage_by_model(self) -> Dict[str, Usage]:
        merged: Dict[str, Usage] = {}
        for item in self.usage:
            if item.model in merged:
                merged[item.model].merge(item)
            else:
                merged[item.model] = Usage(
                    model=item.model,
                    input_tokens=item.input_tokens,
                    output_tokens=item.output_tokens,
                    cached_input_tokens=item.cached_input_tokens,
                    reasoning_tokens=item.reasoning_tokens,
                    tool_calls=dict(item.tool_calls),
                )
        return merged


@dataclass
class ModelPrice:
    """Price per one million tokens and per tool call."""

    input_per_million: float
    output_per_million: float
    cached_input_per_million: float = 0.0
    reasoning_per_million: Optional[float] = None
    tool_call_prices: Dict[str, float] = field(default_factory=dict)


@dataclass
class PriceCatalog:
    """Pricing table keyed by model name."""

    currency: str = "USD"
    models: Dict[str, ModelPrice] = field(default_factory=dict)
    aliases: Dict[str, str] = field(default_factory=dict)
    source: str = "unspecified"
    updated_at: str = "unspecified"

    def resolve_model(self, model: str) -> str:
        return self.aliases.get(model, model)

    def get(self, model: str) -> Optional[ModelPrice]:
        return self.models.get(self.resolve_model(model))


@dataclass
class ModelOverride:
    """Model-specific policy override."""

    max_cost: Optional[float] = None
    soft_limit: Optional[float] = None
    hard_limit: Optional[float] = None
    fallback_model: Optional[str] = None


@dataclass
class BudgetPolicy:
    """Budget rules for a session evaluation."""

    currency: str = "USD"
    max_cost: float = 5.0
    soft_limit: float = 0.8
    hard_limit: float = 1.0
    max_input_tokens: Optional[int] = None
    max_output_tokens: Optional[int] = None
    max_total_tokens: Optional[int] = None
    fallback_model: Optional[str] = None
    split_task_threshold: Optional[float] = 0.9
    require_known_prices: bool = True
    allow_models: List[str] = field(default_factory=list)
    deny_models: List[str] = field(default_factory=list)
    model_overrides: Dict[str, ModelOverride] = field(default_factory=dict)
    tool_call_limits: Dict[str, int] = field(default_factory=dict)
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class ModelCost:
    """Cost contribution for one model."""

    model: str
    priced_as: str
    input_cost: float = 0.0
    output_cost: float = 0.0
    cached_input_cost: float = 0.0
    reasoning_cost: float = 0.0
    tool_cost: float = 0.0
    total_cost: float = 0.0
    currency: str = "USD"
    missing_price: bool = False


@dataclass
class CostReport:
    """Computed cost report."""

    currency: str
    total_cost: float
    by_model: List[ModelCost] = field(default_factory=list)
    total_input_tokens: int = 0
    total_output_tokens: int = 0
    total_cached_input_tokens: int = 0
    total_reasoning_tokens: int = 0
    tool_calls: Dict[str, int] = field(default_factory=dict)
    missing_prices: List[str] = field(default_factory=list)

    def total_tokens(self) -> int:
        return (
            self.total_input_tokens
            + self.total_output_tokens
            + self.total_cached_input_tokens
            + self.total_reasoning_tokens
        )


@dataclass
class PolicyDecision:
    """A single policy finding."""

    code: str
    level: str
    message: str
    details: Dict[str, Any] = field(default_factory=dict)


@dataclass
class Evaluation:
    """Full guardrail evaluation."""

    status: str
    exit_code: int
    session: Session
    cost: CostReport
    policy: BudgetPolicy
    decisions: List[PolicyDecision] = field(default_factory=list)
    recommendations: List[str] = field(default_factory=list)

    def has_hard_block(self) -> bool:
        return any(item.level == "hard" for item in self.decisions)

    def has_soft_warning(self) -> bool:
        return any(item.level == "soft" for item in self.decisions)
