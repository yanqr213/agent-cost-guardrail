import json
import unittest
from xml.etree import ElementTree

from agent_cost_guardrail.api import evaluate_session
from agent_cost_guardrail.config import policy_from_mapping, price_catalog_from_mapping
from agent_cost_guardrail.costing import estimate_cost
from agent_cost_guardrail.errors import PricingError
from agent_cost_guardrail.models import BudgetPolicy, Session, Usage
from agent_cost_guardrail.policy import EXIT_BLOCK, EXIT_OK, EXIT_WARN
from agent_cost_guardrail.reporting import render_json, render_junit, render_markdown


def prices():
    return price_catalog_from_mapping(
        {
            "currency": "USD",
            "models": {
                "expensive": {
                    "input_per_million": 10,
                    "output_per_million": 20,
                    "cached_input_per_million": 1,
                    "reasoning_per_million": 30,
                    "tool_call_prices": {"web": 0.25, "*": 0.01},
                },
                "cheap": {
                    "input_per_million": 1,
                    "output_per_million": 2,
                    "cached_input_per_million": 0.1,
                },
            },
            "aliases": {"expensive-v1": "expensive"},
        }
    )


class CostingTests(unittest.TestCase):
    def test_estimate_cost_calculates_all_components(self):
        session = Session(
            usage=[
                Usage(
                    model="expensive",
                    input_tokens=100000,
                    output_tokens=50000,
                    cached_input_tokens=10000,
                    reasoning_tokens=1000,
                    tool_calls={"web": 2, "shell": 3},
                )
            ]
        )

        report = estimate_cost(session, prices())

        self.assertEqual(report.total_input_tokens, 100000)
        self.assertAlmostEqual(report.total_cost, 2.57, places=6)
        self.assertEqual(report.tool_calls["web"], 2)
        self.assertEqual(report.by_model[0].priced_as, "expensive")

    def test_estimate_cost_uses_alias(self):
        session = Session(usage=[Usage(model="expensive-v1", input_tokens=1000000)])

        report = estimate_cost(session, prices())

        self.assertEqual(report.by_model[0].priced_as, "expensive")
        self.assertEqual(report.total_cost, 10.0)

    def test_estimate_cost_merges_same_model(self):
        session = Session(
            usage=[
                Usage(model="cheap", input_tokens=100),
                Usage(model="cheap", output_tokens=100),
            ]
        )

        report = estimate_cost(session, prices())

        self.assertEqual(len(report.by_model), 1)
        self.assertEqual(report.total_input_tokens, 100)
        self.assertEqual(report.total_output_tokens, 100)

    def test_missing_price_raises_when_required(self):
        session = Session(usage=[Usage(model="unknown", input_tokens=1)])

        with self.assertRaises(PricingError):
            estimate_cost(session, prices(), require_known_prices=True)

    def test_missing_price_is_recorded_when_not_required(self):
        session = Session(usage=[Usage(model="unknown", input_tokens=1)])

        report = estimate_cost(session, prices(), require_known_prices=False)

        self.assertEqual(report.missing_prices, ["unknown"])
        self.assertTrue(report.by_model[0].missing_price)


class PolicyEvaluationTests(unittest.TestCase):
    def test_evaluate_session_passes_under_budget(self):
        session = Session(usage=[Usage(model="cheap", input_tokens=1000, output_tokens=1000)])

        evaluation = evaluate_session(session, policy=BudgetPolicy(max_cost=1), prices=prices())

        self.assertEqual(evaluation.status, "pass")
        self.assertEqual(evaluation.exit_code, EXIT_OK)

    def test_evaluate_session_warns_at_soft_limit(self):
        session = Session(usage=[Usage(model="cheap", input_tokens=800000)])
        policy = BudgetPolicy(max_cost=1, soft_limit=0.8, hard_limit=1)

        evaluation = evaluate_session(session, policy=policy, prices=prices())

        self.assertEqual(evaluation.status, "warn")
        self.assertEqual(evaluation.exit_code, EXIT_WARN)
        self.assertEqual(evaluation.decisions[0].code, "soft_budget_exceeded")

    def test_evaluate_session_blocks_at_hard_limit(self):
        session = Session(usage=[Usage(model="cheap", input_tokens=1000000)])
        policy = BudgetPolicy(max_cost=1, soft_limit=0.8, hard_limit=1)

        evaluation = evaluate_session(session, policy=policy, prices=prices())

        self.assertEqual(evaluation.status, "block")
        self.assertEqual(evaluation.exit_code, EXIT_BLOCK)

    def test_token_limit_blocks(self):
        session = Session(usage=[Usage(model="cheap", input_tokens=10, output_tokens=10)])
        policy = BudgetPolicy(max_cost=100, max_total_tokens=19)

        evaluation = evaluate_session(session, policy=policy, prices=prices())

        self.assertEqual(evaluation.status, "block")
        self.assertIn("total_tokens_exceeded", {item.code for item in evaluation.decisions})

    def test_allow_list_blocks_unknown_model(self):
        session = Session(usage=[Usage(model="cheap", input_tokens=1)])
        policy = BudgetPolicy(max_cost=100, allow_models=["expensive"])

        evaluation = evaluate_session(session, policy=policy, prices=prices())

        self.assertEqual(evaluation.status, "block")
        self.assertIn("model_not_allowed", {item.code for item in evaluation.decisions})

    def test_deny_list_blocks_model(self):
        session = Session(usage=[Usage(model="cheap", input_tokens=1)])
        policy = BudgetPolicy(max_cost=100, deny_models=["cheap"])

        evaluation = evaluate_session(session, policy=policy, prices=prices())

        self.assertEqual(evaluation.status, "block")
        self.assertIn("model_denied", {item.code for item in evaluation.decisions})

    def test_tool_call_limit_blocks(self):
        session = Session(usage=[Usage(model="cheap", tool_calls={"shell": 3})])
        policy = BudgetPolicy(max_cost=100, tool_call_limits={"shell": 2})

        evaluation = evaluate_session(session, policy=policy, prices=prices())

        self.assertEqual(evaluation.status, "block")
        self.assertIn("tool_call_limit_exceeded", {item.code for item in evaluation.decisions})

    def test_model_override_soft_warns(self):
        session = Session(usage=[Usage(model="cheap", input_tokens=500000)])
        policy = policy_from_mapping(
            {
                "max_cost": 100,
                "model_overrides": {
                    "cheap": {"max_cost": 0.5, "soft_limit": 1, "hard_limit": 2}
                },
            }
        )

        evaluation = evaluate_session(session, policy=policy, prices=prices())

        self.assertEqual(evaluation.status, "warn")
        self.assertIn("model_soft_budget_exceeded", {item.code for item in evaluation.decisions})

    def test_currency_mismatch_blocks(self):
        session = Session(usage=[Usage(model="cheap", input_tokens=1)])
        policy = BudgetPolicy(currency="EUR", max_cost=100)

        evaluation = evaluate_session(session, policy=policy, prices=prices())

        self.assertEqual(evaluation.status, "block")
        self.assertIn("currency_mismatch", {item.code for item in evaluation.decisions})

    def test_missing_price_can_be_soft_policy_decision(self):
        catalog = prices()
        session = Session(usage=[Usage(model="unknown", input_tokens=1)])
        policy = BudgetPolicy(max_cost=100, require_known_prices=False)

        evaluation = evaluate_session(session, policy=policy, prices=catalog)

        self.assertEqual(evaluation.status, "warn")
        self.assertIn("missing_prices", {item.code for item in evaluation.decisions})

    def test_recommendations_include_fallback_for_budget(self):
        session = Session(usage=[Usage(model="cheap", input_tokens=1000000)])
        policy = BudgetPolicy(max_cost=0.5, fallback_model="cheaper")

        evaluation = evaluate_session(session, policy=policy, prices=prices())

        self.assertTrue(any("cheaper" in item for item in evaluation.recommendations))


class ReportingTests(unittest.TestCase):
    def test_render_json_excludes_full_transcript(self):
        session = Session(transcript="x" * 1000, usage=[Usage(model="cheap", input_tokens=1)])
        evaluation = evaluate_session(session, policy=BudgetPolicy(max_cost=100), prices=prices())

        data = json.loads(render_json(evaluation))

        self.assertNotIn("transcript", data["session"])
        self.assertEqual(len(data["session"]["transcript_preview"]), 500)

    def test_render_markdown_contains_status_and_table(self):
        session = Session(session_id="s1", usage=[Usage(model="cheap", input_tokens=1)])
        evaluation = evaluate_session(session, policy=BudgetPolicy(max_cost=100), prices=prices())

        markdown = render_markdown(evaluation)

        self.assertIn("Agent Cost Guardrail Report", markdown)
        self.assertIn("| Model |", markdown)
        self.assertIn("PASS", markdown)

    def test_render_junit_pass_has_single_testcase(self):
        session = Session(session_id="s1", usage=[Usage(model="cheap", input_tokens=1)])
        evaluation = evaluate_session(session, policy=BudgetPolicy(max_cost=100), prices=prices())

        root = ElementTree.fromstring(render_junit(evaluation))

        self.assertEqual(root.attrib["tests"], "1")
        self.assertEqual(root.attrib["failures"], "0")
        self.assertEqual(root.find("testcase").attrib["name"], "policy.pass")

    def test_render_junit_hard_decision_becomes_failure(self):
        session = Session(session_id="s1", usage=[Usage(model="cheap", input_tokens=1000000)])
        evaluation = evaluate_session(session, policy=BudgetPolicy(max_cost=1), prices=prices())

        root = ElementTree.fromstring(render_junit(evaluation))

        self.assertEqual(root.attrib["status"], "block")
        self.assertEqual(root.attrib["failures"], "1")
        failure = root.find("testcase/failure")
        self.assertIsNotNone(failure)
        self.assertIn("hard_budget_exceeded", failure.text)

    def test_render_junit_soft_decision_goes_to_system_out(self):
        session = Session(session_id="s1", usage=[Usage(model="cheap", input_tokens=800000)])
        policy = BudgetPolicy(max_cost=1, soft_limit=0.8, hard_limit=1)
        evaluation = evaluate_session(session, policy=policy, prices=prices())

        root = ElementTree.fromstring(render_junit(evaluation))

        self.assertEqual(root.attrib["status"], "warn")
        self.assertEqual(root.attrib["failures"], "0")
        system_out = root.find("testcase/system-out")
        self.assertIsNotNone(system_out)
        self.assertIn("soft_budget_exceeded", system_out.text)


if __name__ == "__main__":
    unittest.main()
