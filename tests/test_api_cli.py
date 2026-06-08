import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree

from agent_cost_guardrail.api import evaluate_files
from agent_cost_guardrail.cli import main


class ApiFileTests(unittest.TestCase):
    def test_evaluate_files_merges_multiple_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            session_one = root / "one.json"
            session_two = root / "two.json"
            policy = root / "policy.json"
            prices = root / "prices.json"
            session_one.write_text('{"usage":{"model":"m","input_tokens":1000}}', encoding="utf-8")
            session_two.write_text('{"usage":{"model":"m","output_tokens":1000}}', encoding="utf-8")
            policy.write_text('{"max_cost":100}', encoding="utf-8")
            prices.write_text(
                '{"models":{"m":{"input_per_million":1,"output_per_million":2}}}',
                encoding="utf-8",
            )

            evaluation = evaluate_files([session_one, session_two], policy_path=policy, prices_path=prices)

        self.assertEqual(evaluation.status, "pass")
        self.assertEqual(evaluation.cost.total_input_tokens, 1000)
        self.assertEqual(evaluation.cost.total_output_tokens, 1000)


class CliTests(unittest.TestCase):
    def test_cli_validate_config_ok(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            policy = root / "policy.json"
            prices = root / "prices.json"
            policy.write_text('{"max_cost":1}', encoding="utf-8")
            prices.write_text(
                '{"models":{"m":{"input_per_million":1,"output_per_million":2}}}',
                encoding="utf-8",
            )
            stdout = io.StringIO()

            with contextlib.redirect_stdout(stdout):
                code = main(["validate-config", "--policy", str(policy), "--prices", str(prices)])

        self.assertEqual(code, 0)
        self.assertIn("configuration ok", stdout.getvalue())

    def test_cli_evaluate_json_stdout(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            session = root / "session.json"
            policy = root / "policy.json"
            prices = root / "prices.json"
            session.write_text('{"usage":{"model":"m","input_tokens":1000}}', encoding="utf-8")
            policy.write_text('{"max_cost":100}', encoding="utf-8")
            prices.write_text(
                '{"models":{"m":{"input_per_million":1,"output_per_million":2}}}',
                encoding="utf-8",
            )
            stdout = io.StringIO()

            with contextlib.redirect_stdout(stdout):
                code = main(
                    [
                        "evaluate",
                        str(session),
                        "--policy",
                        str(policy),
                        "--prices",
                        str(prices),
                        "--format",
                        "json",
                    ]
                )

        self.assertEqual(code, 0)
        data = json.loads(stdout.getvalue())
        self.assertEqual(data["status"], "pass")

    def test_cli_evaluate_markdown_output_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            session = root / "session.json"
            output = root / "report.md"
            prices = root / "prices.json"
            session.write_text('{"usage":{"model":"m","input_tokens":1000}}', encoding="utf-8")
            prices.write_text(
                '{"models":{"m":{"input_per_million":1,"output_per_million":2}}}',
                encoding="utf-8",
            )

            code = main(
                [
                    "evaluate",
                    str(session),
                    "--prices",
                    str(prices),
                    "--format",
                    "markdown",
                    "--output",
                    str(output),
                ]
            )

            content = output.read_text(encoding="utf-8")

        self.assertEqual(code, 0)
        self.assertIn("Agent Cost Guardrail Report", content)

    def test_cli_estimate_json_stdout(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            prices = root / "prices.json"
            prices.write_text(
                '{"models":{"m":{"input_per_million":1,"output_per_million":2,"tool_call_prices":{"shell":0.01}}}}',
                encoding="utf-8",
            )
            stdout = io.StringIO()

            with contextlib.redirect_stdout(stdout):
                code = main(
                    [
                        "estimate",
                        "--model",
                        "m",
                        "--input-tokens",
                        "1000",
                        "--output-tokens",
                        "2000",
                        "--tool",
                        "shell=3",
                        "--prices",
                        str(prices),
                    ]
                )

        self.assertEqual(code, 0)
        data = json.loads(stdout.getvalue())
        self.assertEqual(data["session"]["usage"][0]["model"], "m")
        self.assertEqual(data["cost"]["tool_calls"]["shell"], 3)

    def test_cli_estimate_markdown_output_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            prices = root / "prices.json"
            output = root / "reports" / "estimate.md"
            prices.write_text(
                '{"models":{"m":{"input_per_million":1,"output_per_million":2}}}',
                encoding="utf-8",
            )

            code = main(
                [
                    "estimate",
                    "--model",
                    "m",
                    "--input-tokens",
                    "1000",
                    "--prices",
                    str(prices),
                    "--format",
                    "markdown",
                    "--output",
                    str(output),
                ]
            )

            content = output.read_text(encoding="utf-8")

        self.assertEqual(code, 0)
        self.assertIn("Agent Cost Guardrail Report", content)

    def test_cli_estimate_preserves_block_exit_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            policy = root / "policy.json"
            prices = root / "prices.json"
            policy.write_text('{"max_cost":1,"soft_limit":0.8,"hard_limit":1}', encoding="utf-8")
            prices.write_text(
                '{"models":{"m":{"input_per_million":1,"output_per_million":2}}}',
                encoding="utf-8",
            )
            with contextlib.redirect_stdout(io.StringIO()):
                code = main(
                    [
                        "estimate",
                        "--model",
                        "m",
                        "--input-tokens",
                        "1000000",
                        "--policy",
                        str(policy),
                        "--prices",
                        str(prices),
                    ]
                )

        self.assertEqual(code, 2)

    def test_cli_estimate_rejects_bad_tool_count(self):
        stderr = io.StringIO()

        with contextlib.redirect_stderr(stderr):
            code = main(["estimate", "--model", "m", "--tool", "shell=bad"])

        self.assertEqual(code, 3)
        self.assertIn("tool estimate count", stderr.getvalue())

    def test_cli_evaluate_junit_output_file_preserves_exit_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            session = root / "session.json"
            output = root / "nested" / "guardrail.xml"
            policy = root / "policy.json"
            prices = root / "prices.json"
            session.write_text('{"usage":{"model":"m","input_tokens":1000000}}', encoding="utf-8")
            policy.write_text('{"max_cost":1,"soft_limit":0.8,"hard_limit":1}', encoding="utf-8")
            prices.write_text(
                '{"models":{"m":{"input_per_million":1,"output_per_million":2}}}',
                encoding="utf-8",
            )

            code = main(
                [
                    "evaluate",
                    str(session),
                    "--policy",
                    str(policy),
                    "--prices",
                    str(prices),
                    "--format",
                    "junit",
                    "--output",
                    str(output),
                ]
            )

            root_xml = ElementTree.fromstring(output.read_text(encoding="utf-8"))

        self.assertEqual(code, 2)
        self.assertEqual(root_xml.attrib["failures"], "1")

    def test_cli_returns_warn_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            session = root / "session.json"
            policy = root / "policy.json"
            prices = root / "prices.json"
            session.write_text('{"usage":{"model":"m","input_tokens":800000}}', encoding="utf-8")
            policy.write_text('{"max_cost":1,"soft_limit":0.8,"hard_limit":1}', encoding="utf-8")
            prices.write_text(
                '{"models":{"m":{"input_per_million":1,"output_per_million":2}}}',
                encoding="utf-8",
            )

            with contextlib.redirect_stdout(io.StringIO()):
                code = main(["evaluate", str(session), "--policy", str(policy), "--prices", str(prices)])

        self.assertEqual(code, 1)

    def test_cli_always_zero_overrides_warn_or_block(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            session = root / "session.json"
            policy = root / "policy.json"
            prices = root / "prices.json"
            session.write_text('{"usage":{"model":"m","input_tokens":1000000}}', encoding="utf-8")
            policy.write_text('{"max_cost":1,"soft_limit":0.8,"hard_limit":1}', encoding="utf-8")
            prices.write_text(
                '{"models":{"m":{"input_per_million":1,"output_per_million":2}}}',
                encoding="utf-8",
            )

            with contextlib.redirect_stdout(io.StringIO()):
                code = main(
                    [
                        "evaluate",
                        str(session),
                        "--policy",
                        str(policy),
                        "--prices",
                        str(prices),
                        "--always-zero",
                    ]
                )

        self.assertEqual(code, 0)

    def test_cli_returns_error_code_for_bad_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            policy = root / "bad-policy.json"
            policy.write_text('{"soft_limit":2,"hard_limit":1}', encoding="utf-8")
            stderr = io.StringIO()

            with contextlib.redirect_stderr(stderr):
                code = main(["validate-config", "--policy", str(policy)])

        self.assertEqual(code, 3)
        self.assertIn("soft_limit", stderr.getvalue())

    def test_cli_init_writes_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stdout = io.StringIO()

            with contextlib.redirect_stdout(stdout):
                code = main(["init", "--directory", str(root)])

            policy = root / "policy.json"
            prices = root / "prices.json"
            expected_policy = policy.exists()
            expected_prices = prices.exists()

        self.assertEqual(code, 0)
        self.assertIn("wrote 2", stdout.getvalue())
        self.assertTrue(expected_policy)
        self.assertTrue(expected_prices)

    def test_cli_help_returns_zero(self):
        stdout = io.StringIO()

        with contextlib.redirect_stdout(stdout):
            code = main([])

        self.assertEqual(code, 0)
        self.assertIn("evaluate", stdout.getvalue())


if __name__ == "__main__":
    unittest.main()
