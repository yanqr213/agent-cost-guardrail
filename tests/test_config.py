import unittest

from agent_cost_guardrail.config import policy_from_mapping, price_catalog_from_mapping
from agent_cost_guardrail.errors import ConfigError


class PriceCatalogConfigTests(unittest.TestCase):
    def test_price_catalog_loads_models_and_aliases(self):
        catalog = price_catalog_from_mapping(
            {
                "currency": "USD",
                "models": {
                    "m1": {
                        "input_per_million": 1,
                        "output_per_million": 2,
                        "cached_input_per_million": 0.5,
                    }
                },
                "aliases": {"m1-latest": "m1"},
            }
        )

        self.assertEqual(catalog.currency, "USD")
        self.assertEqual(catalog.resolve_model("m1-latest"), "m1")
        self.assertEqual(catalog.get("m1-latest").output_per_million, 2)

    def test_price_catalog_requires_models(self):
        with self.assertRaises(ConfigError):
            price_catalog_from_mapping({"models": {}})

    def test_price_catalog_rejects_unknown_alias_target(self):
        with self.assertRaises(ConfigError):
            price_catalog_from_mapping(
                {
                    "models": {
                        "m1": {"input_per_million": 1, "output_per_million": 2},
                    },
                    "aliases": {"missing-alias": "missing"},
                }
            )

    def test_price_catalog_rejects_negative_price(self):
        with self.assertRaises(ConfigError):
            price_catalog_from_mapping(
                {
                    "models": {
                        "m1": {"input_per_million": -1, "output_per_million": 2},
                    }
                }
            )

    def test_price_catalog_accepts_tool_wildcard(self):
        catalog = price_catalog_from_mapping(
            {
                "models": {
                    "m1": {
                        "input_per_million": 1,
                        "output_per_million": 2,
                        "tool_call_prices": {"*": 0.01},
                    }
                }
            }
        )
        self.assertEqual(catalog.models["m1"].tool_call_prices["*"], 0.01)


class PolicyConfigTests(unittest.TestCase):
    def test_policy_defaults(self):
        policy = policy_from_mapping({})

        self.assertEqual(policy.currency, "USD")
        self.assertEqual(policy.max_cost, 5.0)
        self.assertTrue(policy.require_known_prices)

    def test_policy_loads_limits_and_overrides(self):
        policy = policy_from_mapping(
            {
                "max_cost": "2.5",
                "soft_limit": 0.5,
                "hard_limit": 1,
                "max_total_tokens": "100",
                "fallback_model": "cheap",
                "allow_models": ["expensive", "cheap"],
                "tool_call_limits": {"shell": "3"},
                "model_overrides": {
                    "expensive": {"max_cost": 1, "fallback_model": "cheap"}
                },
            }
        )

        self.assertEqual(policy.max_cost, 2.5)
        self.assertEqual(policy.max_total_tokens, 100)
        self.assertEqual(policy.tool_call_limits["shell"], 3)
        self.assertEqual(policy.model_overrides["expensive"].fallback_model, "cheap")

    def test_policy_rejects_soft_above_hard(self):
        with self.assertRaises(ConfigError):
            policy_from_mapping({"soft_limit": 1.1, "hard_limit": 1.0})

    def test_policy_rejects_zero_hard_limit(self):
        with self.assertRaises(ConfigError):
            policy_from_mapping({"hard_limit": 0})

    def test_policy_rejects_bad_allow_models(self):
        with self.assertRaises(ConfigError):
            policy_from_mapping({"allow_models": ["ok", 3]})

    def test_policy_rejects_bad_tool_limits(self):
        with self.assertRaises(ConfigError):
            policy_from_mapping({"tool_call_limits": {"shell": -1}})

    def test_policy_accepts_false_require_known_prices_string(self):
        policy = policy_from_mapping({"require_known_prices": "false"})

        self.assertFalse(policy.require_known_prices)


if __name__ == "__main__":
    unittest.main()
