import tempfile
import unittest
from pathlib import Path

from agent_cost_guardrail.errors import ParseError
from agent_cost_guardrail.parsers import (
    merge_sessions,
    parse_jsonl_session,
    parse_session_file,
    parse_text_transcript,
    session_from_mapping,
    usage_from_mapping,
)


class UsageParserTests(unittest.TestCase):
    def test_usage_from_mapping_accepts_aliases(self):
        usage = usage_from_mapping(
            {
                "model_name": "m1",
                "prompt_tokens": 10,
                "completion_tokens": 20,
                "cached_tokens": 3,
                "thinking_tokens": 4,
            }
        )

        self.assertEqual(usage.model, "m1")
        self.assertEqual(usage.input_tokens, 10)
        self.assertEqual(usage.output_tokens, 20)
        self.assertEqual(usage.cached_input_tokens, 3)
        self.assertEqual(usage.reasoning_tokens, 4)

    def test_usage_from_mapping_counts_tool_list(self):
        usage = usage_from_mapping(
            {
                "model": "m1",
                "tool_calls": ["shell", "shell", {"name": "web", "count": 2}],
            }
        )

        self.assertEqual(usage.tool_calls, {"shell": 2, "web": 2})

    def test_usage_from_mapping_rejects_missing_model(self):
        with self.assertRaises(Exception):
            usage_from_mapping({"input_tokens": 1})

    def test_session_from_mapping_supports_single_usage_object(self):
        session = session_from_mapping(
            {
                "id": "s1",
                "usage": {"model": "m1", "input_tokens": 1},
                "transcript": ["hello", "world"],
            }
        )

        self.assertEqual(session.session_id, "s1")
        self.assertEqual(session.transcript, "hello\nworld")
        self.assertEqual(len(session.usage), 1)

    def test_session_from_mapping_supports_top_level_usage(self):
        session = session_from_mapping({"model": "m1", "input_tokens": 5})

        self.assertEqual(session.usage[0].input_tokens, 5)


class FileParserTests(unittest.TestCase):
    def test_parse_json_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "session.json"
            path.write_text('{"session_id":"s","usage":[{"model":"m","input_tokens":1}]}', encoding="utf-8")

            session = parse_session_file(path)

        self.assertEqual(session.session_id, "s")
        self.assertEqual(session.usage[0].model, "m")

    def test_parse_jsonl_session(self):
        session = parse_jsonl_session(
            "\n".join(
                [
                    '{"type":"message","session_id":"s","message":"hello"}',
                    '{"type":"usage","model":"m","input_tokens":10,"output_tokens":5}',
                    '{"type":"tool","tool":"shell","message":"ran"}',
                ]
            )
        )

        self.assertEqual(session.session_id, "s")
        self.assertEqual(session.transcript, "hello\nran")
        self.assertEqual(session.usage[0].tool_calls["shell"], 1)

    def test_parse_jsonl_rejects_non_object_line(self):
        with self.assertRaises(ParseError):
            parse_jsonl_session("[1, 2, 3]")

    def test_parse_text_transcript_extracts_tokens_and_tools(self):
        session = parse_text_transcript(
            """
            session_id: abc
            model: gpt-test
            input_tokens: 10
            prompt tokens: 5
            output_tokens: 7
            cached_input_tokens: 2
            reasoning_tokens: 3
            tool: shell
            tool: shell
            """
        )

        usage = session.usage[0]
        self.assertEqual(session.session_id, "abc")
        self.assertEqual(usage.model, "gpt-test")
        self.assertEqual(usage.input_tokens, 15)
        self.assertEqual(usage.output_tokens, 7)
        self.assertEqual(usage.cached_input_tokens, 2)
        self.assertEqual(usage.reasoning_tokens, 3)
        self.assertEqual(usage.tool_calls["shell"], 2)

    def test_parse_empty_text_has_no_usage(self):
        session = parse_text_transcript("hello only")

        self.assertEqual(session.usage, [])

    def test_merge_sessions_combines_usage(self):
        one = session_from_mapping({"session_id": "a", "usage": {"model": "m", "input_tokens": 1}})
        two = session_from_mapping({"session_id": "b", "usage": {"model": "m", "input_tokens": 2}})

        merged = merge_sessions([one, two])

        self.assertEqual(merged.session_id, "a+b")
        self.assertEqual(len(merged.usage), 2)

    def test_parse_invalid_json_file_raises_parse_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.json"
            path.write_text("{bad", encoding="utf-8")
            with self.assertRaises(ParseError):
                parse_session_file(path)


if __name__ == "__main__":
    unittest.main()
