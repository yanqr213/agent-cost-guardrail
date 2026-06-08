"""Cost calculation."""

from __future__ import annotations

from .errors import PricingError
from .models import CostReport, ModelCost, PriceCatalog, Session
from .util import merge_dict_counts, round_money


def estimate_cost(session: Session, catalog: PriceCatalog, require_known_prices: bool = True) -> CostReport:
    by_model = []
    total_cost = 0.0
    total_input_tokens = 0
    total_output_tokens = 0
    total_cached_input_tokens = 0
    total_reasoning_tokens = 0
    all_tool_calls = {}
    missing_prices = []

    for model, usage in session.usage_by_model().items():
        priced_as = catalog.resolve_model(model)
        price = catalog.get(model)
        total_input_tokens += usage.input_tokens
        total_output_tokens += usage.output_tokens
        total_cached_input_tokens += usage.cached_input_tokens
        total_reasoning_tokens += usage.reasoning_tokens
        merge_dict_counts(all_tool_calls, usage.tool_calls)

        if price is None:
            missing_prices.append(model)
            by_model.append(
                ModelCost(
                    model=model,
                    priced_as=priced_as,
                    currency=catalog.currency,
                    missing_price=True,
                )
            )
            continue

        input_cost = usage.input_tokens * price.input_per_million / 1_000_000
        output_cost = usage.output_tokens * price.output_per_million / 1_000_000
        cached_cost = usage.cached_input_tokens * price.cached_input_per_million / 1_000_000
        reasoning_rate = (
            price.reasoning_per_million
            if price.reasoning_per_million is not None
            else price.output_per_million
        )
        reasoning_cost = usage.reasoning_tokens * reasoning_rate / 1_000_000
        tool_cost = sum(
            count * price.tool_call_prices.get(name, price.tool_call_prices.get("*", 0.0))
            for name, count in usage.tool_calls.items()
        )
        model_total = input_cost + output_cost + cached_cost + reasoning_cost + tool_cost
        total_cost += model_total
        by_model.append(
            ModelCost(
                model=model,
                priced_as=priced_as,
                input_cost=round_money(input_cost),
                output_cost=round_money(output_cost),
                cached_input_cost=round_money(cached_cost),
                reasoning_cost=round_money(reasoning_cost),
                tool_cost=round_money(tool_cost),
                total_cost=round_money(model_total),
                currency=catalog.currency,
            )
        )

    if missing_prices and require_known_prices:
        raise PricingError(f"missing prices for model(s): {', '.join(sorted(missing_prices))}")

    return CostReport(
        currency=catalog.currency,
        total_cost=round_money(total_cost),
        by_model=by_model,
        total_input_tokens=total_input_tokens,
        total_output_tokens=total_output_tokens,
        total_cached_input_tokens=total_cached_input_tokens,
        total_reasoning_tokens=total_reasoning_tokens,
        tool_calls=all_tool_calls,
        missing_prices=sorted(missing_prices),
    )
