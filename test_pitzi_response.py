import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock

from orders import get_cart
from pitzi_chat import PitziChat
from pitzi_demo import DemoSession, demo_database
from pitzi_llm import mock_model
from pitzi_response import MultipleToolCalls, ToolCall, parse_completion


def example():
    # Independent of the demo response builder so the two can't drift together.
    return {
        "id": "chatcmpl-42",
        "object": "chat.completion",
        "choices": [{
            "index": 0,
            "finish_reason": "tool_calls",
            "message": {
                "role": "assistant",
                "content": None,
                "tool_calls": [{
                    "id": "call_42",
                    "type": "function",
                    "function": {"name": "set_quantity", "arguments": '{"code":"pizza","quantity":2}'},
                }],
            },
        }],
    }


class ResponseTests(unittest.TestCase):
    def assert_blocked(self, response):
        tool = Mock()
        chat = PitziChat(call_tool=tool, model=Mock(return_value=response))
        self.assertIn("couldn't read", chat.reply("Two family pizzas"))
        tool.assert_not_called()

    def test_parse_envelope_and_arguments_and_keep_id_local(self):
        expected = ToolCall("call_42", "set_quantity", {"code": "pizza", "quantity": 2})
        self.assertEqual(parse_completion(example()), expected)
        self.assertEqual(parse_completion(json.dumps(example())), expected)
        tool = Mock(return_value={"ok": True, "code": "pizza", "quantity": 2, "total_agorot": 9500})
        chat = PitziChat(call_tool=tool, model=Mock(return_value=example()))
        self.assertIn("₪95.00", chat.reply("Two family pizzas"))
        tool.assert_called_once_with({"tool": "set_quantity", "args": {"code": "pizza", "quantity": 2}})

    def test_text_that_looks_like_a_request_never_runs(self):
        text = '{"tool":"set_quantity","args":{"code":"pizza","quantity":2}}'
        response = {"choices": [{"finish_reason": "stop",
                                 "message": {"role": "assistant", "content": text}}]}
        self.assertEqual(parse_completion(response), text)
        tool = Mock()
        chat = PitziChat(call_tool=tool, model=Mock(return_value=response))
        self.assertEqual(chat.reply("Some pizza please"), text)
        tool.assert_not_called()

    def test_multiple_calls_never_execute_the_first(self):
        response = example()
        calls = response["choices"][0]["message"]["tool_calls"]
        calls.append({**calls[0], "id": "call_43"})
        with self.assertRaises(MultipleToolCalls):
            parse_completion(response)
        tool = Mock()
        chat = PitziChat(call_tool=tool, model=Mock(return_value=response))
        self.assertIn("one action", chat.reply("Two family pizzas and show my orders"))
        tool.assert_not_called()

    def test_ambiguous_or_incomplete_choices(self):
        choice = example()["choices"][0]
        for choices in (None, [], [choice, choice], [None], [{}]):
            with self.subTest(choices=choices):
                self.assert_blocked({"choices": choices})
        for reason in ("length", "content_filter", None, "stop", "function_call"):
            with self.subTest(reason=reason):
                self.assert_blocked({"choices": [{**choice, "finish_reason": reason}]})

    def test_wrong_role_refusal_or_missing_calls(self):
        for fields in ({"role": "user"}, {"refusal": "declined"}, {"content": {}}, {"tool_calls": None},
                       {"tool_calls": []}, {"tool_calls": "bad"}, {"function_call": {}}):
            with self.subTest(fields=fields):
                response = example()
                response["choices"][0]["message"].update(fields)
                self.assert_blocked(response)

    def test_invalid_function_and_argument_formats(self):
        for fields in ({"id": ""}, {"type": "custom"}, {"function": None},
                       {"function": {"name": "", "arguments": "{}"}}):
            with self.subTest(fields=fields):
                response = example()
                response["choices"][0]["message"]["tool_calls"][0].update(fields)
                self.assert_blocked(response)
        for arguments in ('{', '[]', {}, None, '{"quantity":NaN}',
                          '{"code":"pizza","quantity":1,"quantity":2}'):
            with self.subTest(arguments=arguments):
                response = example()
                response["choices"][0]["message"]["tool_calls"][0]["function"]["arguments"] = arguments
                self.assert_blocked(response)

    def test_price_question_and_multi_action_leave_saved_quantity_unchanged(self):
        with demo_database() as db:
            tool = Mock(wraps=DemoSession(db, "dana").call_tool)
            chat = PitziChat(call_tool=tool, model=mock_model, history_available=True)
            chat.reply("One family pizza")
            tool.reset_mock()
            self.assertIn("unchanged", chat.reply("How much would two family pizzas cost?"))
            self.assertIn("Which order", chat.reply("Just one"))
            self.assertIn("one action", chat.reply("Two family pizzas and show my orders"))
            tool.assert_not_called()
            self.assertEqual(get_cart(db, "C001")[0].quantity, 1)

    def test_preview_prints_a_complete_parseable_response(self):
        script = Path(__file__).with_name("pitzi_chat.py")
        preview = subprocess.run([sys.executable, "-B", str(script), "--show-response"],
                                 input="", capture_output=True, encoding="utf-8", check=True)
        self.assertEqual(parse_completion(preview.stdout).as_request(),
                         {"tool": "set_quantity", "args": {"code": "pizza", "quantity": 2}})
