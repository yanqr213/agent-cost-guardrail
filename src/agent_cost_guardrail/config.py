"""Load and validate policy and price configuration."""

from __future__ import annotations

import importlib.resources
from pathlib import Path
from typing import Any, Dict, Mapping, Optional

from .errors import ConfigError, ParseError
from .models import BudgetPolicy, ModelOverride, ModelPrice, PriceCatalog
from .util import (
    as_bool,
    as_float,
    as_int,
    as_optional_float,
    as_optional_int,
    ensure_mapping,
    list_of_strings,
    load_json_file,
)


def _model_price_from_mapping(data: Mapping[str, Any], context: str) -> ModelPrice:
    tool_prices: Dict[str, float] = {}
    raw_tool_prices = data.get("tool_call_prices", data.get("tools", {}))
    if raw_tool_prices is None:
        raw_tool_prices = {}
    if not isinstance(raw_tool_prices, Mapping):
        raise ConfigError(f"{context}.tool_call_prices must be an object")
    for name, value in raw_tool_prices.items():
        tool_prices[str(name)] = as_float(value, f"{context}.tool_call_prices.{name}")

    reasoning = data.get("reasoning_per_million")
    return ModelPrice(
        input_per_million=as_float(data.get("input_per_million"), f"{context}.input_per_million"),
        output_per_million=as_float(data.get("output_per_million"), f"{context}.output_per_million"),
        cached_input_per_million=as_float(
            data.get("cached_input_per_million", 0.0),
            f"{context}.cached_input_per_million",
        ),
        reasoning_per_million=as_optional_float(
            reasoning,
            f"{context}.reasoning_per_million",
        ),
        tool_call_prices=tool_prices,
    )


def price_catalog_from_mapping(data: Mapping[str, Any], context: str = "prices") -> PriceCatalog:
    data = ensure_mapping(data, context)
    raw_models = data.get("models")
    if not isinstance(raw_models, Mapping) or not raw_models:
        raise ConfigError(f"{context}.models must be a non-empty object")

    models = {
        str(name): _model_price_from_mapping(ensure_mapping(value, f"{context}.models.{name}"), f"{context}.models.{name}")
        for name, value in raw_models.items()
    }

    raw_aliases = data.get("aliases", {})
    if raw_aliases is None:
        raw_aliases = {}
    if not isinstance(raw_aliases, Mapping):
        raise ConfigError(f"{context}.aliases must be an object")
    aliases = {str(alias): str(target) for alias, target in raw_aliases.items()}
    missing_alias_targets = sorted({target for target in aliases.values() if target not in models})
    if missing_alias_targets:
        raise ConfigError(f"{context}.aliases points to unknown models: {', '.join(missing_alias_targets)}")

    return PriceCatalog(
        currency=str(data.get("currency", "USD")),
        models=models,
        aliases=aliases,
        source=str(data.get("source", "unspecified")),
        updated_at=str(data.get("updated_at", "unspecified")),
    )


def load_price_catalog(path: Optional[Path] = None) -> PriceCatalog:
    if path is None:
        with importlib.resources.files("agent_cost_guardrail.data").joinpath("default_prices.json").open(
            "r",
            encoding="utf-8",
        ) as handle:
            import json

            data = json.load(handle)
    else:
        try:
            data = load_json_file(path)
        except ParseError as exc:
            raise ConfigError(str(exc)) from exc
    return price_catalog_from_mapping(data)


def _model_override_from_mapping(data: Mapping[str, Any], context: str) -> ModelOverride:
    return ModelOverride(
        max_cost=as_optional_float(data.get("max_cost"), f"{context}.max_cost"),
        soft_limit=as_optional_float(data.get("soft_limit"), f"{context}.soft_limit"),
        hard_limit=as_optional_float(data.get("hard_limit"), f"{context}.hard_limit"),
        fallback_model=data.get("fallback_model"),
    )


def policy_from_mapping(data: Mapping[str, Any], context: str = "policy") -> BudgetPolicy:
    data = ensure_mapping(data, context)

    soft_limit = as_float(data.get("soft_limit", 0.8), f"{context}.soft_limit")
    hard_limit = as_float(data.get("hard_limit", 1.0), f"{context}.hard_limit")
    if hard_limit <= 0:
        raise ConfigError(f"{context}.hard_limit must be > 0")
    if soft_limit > hard_limit:
        raise ConfigError(f"{context}.soft_limit must be <= hard_limit")

    raw_overrides = data.get("model_overrides", {})
    if raw_overrides is None:
        raw_overrides = {}
    if not isinstance(raw_overrides, Mapping):
        raise ConfigError(f"{context}.model_overrides must be an object")
    overrides = {
        str(name): _model_override_from_mapping(
            ensure_mapping(value, f"{context}.model_overrides.{name}"),
            f"{context}.model_overrides.{name}",
        )
        for name, value in raw_overrides.items()
    }

    raw_tool_limits = data.get("tool_call_limits", {})
    if raw_tool_limits is None:
        raw_tool_limits = {}
    if not isinstance(raw_tool_limits, Mapping):
        raise ConfigError(f"{context}.tool_call_limits must be an object")
    tool_limits = {
        str(name): as_int(value, f"{context}.tool_call_limits.{name}")
        for name, value in raw_tool_limits.items()
    }

    metadata = data.get("metadata", {})
    if metadata is None:
        metadata = {}
    if not isinstance(metadata, Mapping):
        raise ConfigError(f"{context}.metadata must be an object")

    return BudgetPolicy(
        currency=str(data.get("currency", "USD")),
        max_cost=as_float(data.get("max_cost", 5.0), f"{context}.max_cost"),
        soft_limit=soft_limit,
        hard_limit=hard_limit,
        max_input_tokens=as_optional_int(data.get("max_input_tokens"), f"{context}.max_input_tokens"),
        max_output_tokens=as_optional_int(data.get("max_output_tokens"), f"{context}.max_output_tokens"),
        max_total_tokens=as_optional_int(data.get("max_total_tokens"), f"{context}.max_total_tokens"),
        fallback_model=data.get("fallback_model"),
        split_task_threshold=as_optional_float(
            data.get("split_task_threshold", 0.9),
            f"{context}.split_task_threshold",
        ),
        require_known_prices=as_bool(
            data.get("require_known_prices", True),
            f"{context}.require_known_prices",
            default=True,
        ),
        allow_models=list_of_strings(data.get("allow_models"), f"{context}.allow_models"),
        deny_models=list_of_strings(data.get("deny_models"), f"{context}.deny_models"),
        model_overrides=overrides,
        tool_call_limits=tool_limits,
        metadata=dict(metadata),
    )


def load_policy(path: Optional[Path] = None) -> BudgetPolicy:
    if path is None:
        return BudgetPolicy()
    try:
        data = load_json_file(path)
    except ParseError as exc:
        raise ConfigError(str(exc)) from exc
    return policy_from_mapping(data)
