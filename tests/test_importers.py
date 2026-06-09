import json
import tempfile
import unittest
from pathlib import Path

from agent_cost_guardrail.errors import ParseError
from agent_cost_guardrail.importers import import_usage_file, import_usage_files, session_to_json


class ImporterTests(unittest.TestCase):
    def write_json(self, root, name, payload):
        path = Path(root) / name
        path.write_text(json.dumps(payload), encoding="utf-8")
        return path

    def write_jsonl(self, root, name, rows):
        path = Path(root) / name
        path.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")
        return path

    def test_openai_responses_usage(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write_json(
                tmp,
                "openai.json",
                {
                    "id": "resp-1",
                    "model": "gpt-4.1-mini",
                    "usage": {
                        "input_tokens": 100,
                        "output_tokens": 20,
                        "cached_input_tokens": 10,
                        "output_tokens_details": {"reasoning_tokens": 3},
                    },
                    "tool_calls": [{"name": "web_search", "count": 2}],
                },
            )

            session = import_usage_file(path, provider="openai")

        usage = session.usage[0]
        self.assertEqual(session.session_id, "resp-1")
        self.assertEqual(usage.model, "gpt-4.1-mini")
        self.assertEqual(usage.input_tokens, 100)
        self.assertEqual(usage.output_tokens, 20)
        self.assertEqual(usage.cached_input_tokens, 10)
        self.assertEqual(usage.reasoning_tokens, 3)
        self.assertEqual(usage.tool_calls["web_search"], 2)

    def test_anthropic_usage_cache_and_thinking(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write_json(
                tmp,
                "claude.json",
                {
                    "id": "msg-1",
                    "model": "claude-sonnet-4",
                    "usage": {
                        "input_tokens": 80,
                        "cache_creation_input_tokens": 5,
                        "cache_read_input_tokens": 7,
                        "output_tokens": 25,
                        "thinking_tokens": 9,
                    },
                },
            )

            session = import_usage_file(path, provider="anthropic")

        usage = session.usage[0]
        self.assertEqual(usage.input_tokens, 85)
        self.assertEqual(usage.cached_input_tokens, 7)
        self.assertEqual(usage.reasoning_tokens, 9)

    def test_litellm_jsonl_usage(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write_jsonl(
                tmp,
                "litellm.jsonl",
                [
                    {
                        "request_id": "req-1",
                        "model": "openai/gpt-4.1-mini",
                        "prompt_tokens": 1000,
                        "completion_tokens": 200,
                        "prompt_tokens_details": {"cached_tokens": 300},
                        "completion_tokens_details": {"reasoning_tokens": 11},
                    }
                ],
            )

            session = import_usage_file(path, provider="litellm")

        usage = session.usage[0]
        self.assertEqual(session.session_id, "req-1")
        self.assertEqual(usage.model, "openai/gpt-4.1-mini")
        self.assertEqual(usage.cached_input_tokens, 300)
        self.assertEqual(usage.reasoning_tokens, 11)

    def test_codex_usage_and_tool_events(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write_jsonl(
                tmp,
                "codex.jsonl",
                [
                    {"type": "usage", "session_id": "codex-1", "model": "gpt-4.1-mini", "input_tokens": 500, "output_tokens": 80},
                    {"type": "tool", "session_id": "codex-1", "tool": "shell"},
                    {"type": "tool", "session_id": "codex-1", "tool": "apply_patch"},
                ],
            )

            session = import_usage_file(path, provider="codex")

        usage = session.usage[0]
        self.assertEqual(session.session_id, "codex-1")
        self.assertEqual(usage.tool_calls, {"shell": 1, "apply_patch": 1})

    def test_auto_detect_and_merge_multiple_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            openai = self.write_json(tmp, "openai.json", {"model": "m1", "usage": {"input_tokens": 10}})
            litellm = self.write_json(tmp, "litellm.json", {"model": "m2", "prompt_tokens": 20, "completion_tokens": 2})

            session = import_usage_files([openai, litellm], provider="auto", session_id="merged")
            payload = json.loads(session_to_json(session))

        self.assertEqual(session.session_id, "merged")
        self.assertEqual(len(session.usage), 2)
        self.assertEqual(payload["metadata"]["import_provider"], "auto")

    def test_import_usage_files_accepts_generator_and_rejects_empty_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write_json(tmp, "openai.json", {"model": "m1", "usage": {"input_tokens": 10}})

            session = import_usage_files((item for item in [path]), provider="openai")

        self.assertEqual(session.metadata["imported_files"], [str(path)])
        with self.assertRaises(ParseError):
            import_usage_files([], provider="openai")

    def test_auto_detects_openai_chat_and_claude_without_cache_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            chat = self.write_json(
                tmp,
                "chat.json",
                {
                    "id": "chatcmpl-1",
                    "object": "chat.completion",
                    "model": "gpt-4.1-mini",
                    "usage": {"prompt_tokens": 12, "completion_tokens": 4},
                },
            )
            claude = self.write_json(
                tmp,
                "claude.json",
                {
                    "id": "msg-1",
                    "model": "claude-haiku-3.5",
                    "usage": {"input_tokens": 7, "output_tokens": 3},
                },
            )

            openai_session = import_usage_file(chat, provider="auto")
            claude_session = import_usage_file(claude, provider="auto")

        self.assertEqual(openai_session.metadata["provider"], "openai")
        self.assertEqual(openai_session.usage[0].input_tokens, 12)
        self.assertEqual(claude_session.metadata["provider"], "anthropic")
        self.assertEqual(claude_session.usage[0].output_tokens, 3)

    def test_auto_detects_codex_usage_events(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write_jsonl(
                tmp,
                "codex.jsonl",
                [
                    {"type": "usage", "session_id": "codex-auto", "model": "gpt-4.1-mini", "input_tokens": 5},
                    {"type": "tool", "session_id": "codex-auto", "tool": "shell"},
                ],
            )

            session = import_usage_file(path, provider="auto")

        self.assertEqual(session.metadata["provider"], "codex")
        self.assertEqual(session.usage[0].tool_calls, {"shell": 1})


if __name__ == "__main__":
    unittest.main()
