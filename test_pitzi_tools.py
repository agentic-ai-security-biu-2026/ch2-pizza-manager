import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from pitzi_chat import PitziChat
from pitzi_llm import mock_completion, mock_model
from pitzi_policy import is_request_allowed
from pitzi_tools import get_tool_definitions


class ToolDefinitionTests(unittest.TestCase):
    def test_cart_schema_matches_the_practice_policy(self):
        cart, = get_tool_definitions(include_history=False)
        self.assertEqual(cart["type"], "function")
        self.assertEqual(cart["function"]["name"], "set_quantity")
        schema = cart["function"]["parameters"]
        self.assertEqual(schema["type"], "object")
        self.assertEqual(set(schema["required"]), {"code", "quantity"})
        self.assertIs(schema["additionalProperties"], False)
        self.assertEqual(schema["properties"], {
            "code": {"type": "string", "enum": ["pizza"]},
            "quantity": {"type": "integer", "enum": [1, 2]},
        })
        for quantity in schema["properties"]["quantity"]["enum"]:
            self.assertTrue(is_request_allowed({"tool": "set_quantity",
                                                "args": {"code": "pizza", "quantity": quantity}}))

    def test_history_accepts_no_arguments(self):
        cart, history = get_tool_definitions(include_history=True)
        self.assertEqual(history["function"]["name"], "get_order_history")
        self.assertEqual(history["function"]["parameters"],
                         {"type": "object", "properties": {}, "additionalProperties": False})
        self.assertTrue(is_request_allowed({"tool": "get_order_history", "args": {}}))

    def test_allowlist_filters_definitions(self):
        with patch("pitzi_policy.ALLOWED_TOOLS", frozenset({"get_order_history", "new_tool"})):
            history, = get_tool_definitions(include_history=True)
            self.assertEqual(history["function"]["name"], "get_order_history")
            self.assertEqual(get_tool_definitions(include_history=False), [])
        with patch("pitzi_policy.ALLOWED_TOOLS", frozenset()):
            self.assertEqual(get_tool_definitions(include_history=True), [])

    def test_one_turn_cannot_modify_the_next_turns_schema(self):
        first = get_tool_definitions(include_history=False)
        first[0]["function"]["parameters"]["properties"]["quantity"]["enum"].append(3)
        second = get_tool_definitions(include_history=False)
        self.assertEqual(second[0]["function"]["parameters"]["properties"]["quantity"]["enum"], [1, 2])

    def test_history_without_demo_customer_never_calls_tool(self):
        tool = Mock()
        chat = PitziChat(call_tool=tool, model=mock_model)
        self.assertIn("isn't available", chat.reply("history"))
        tool.assert_not_called()

    def test_unoffered_history_proposal_is_blocked_even_if_valid(self):
        tool = Mock()
        model = Mock(return_value=mock_completion({"tool": "get_order_history", "args": {}}))
        chat = PitziChat(call_tool=tool, model=model)
        self.assertIn("can't perform", chat.reply("history"))
        tool.assert_not_called()

    def test_checkout_is_never_offered_or_executed(self):
        model = Mock(wraps=mock_model)
        tool = Mock()
        chat = PitziChat(call_tool=tool, model=model, history_available=True)
        self.assertIn("cannot place orders", chat.reply("checkout"))
        self.assertEqual(model.call_args.kwargs["tools"], get_tool_definitions(include_history=True))
        tool.assert_not_called()

    def test_preview_prints_only_the_definitions_and_exits(self):
        script = Path(__file__).with_name("pitzi_chat.py")
        for options in ([], ["--demo-as", "dana"], ["--demo-as", "noa"]):
            with self.subTest(options=options):
                result = subprocess.run([sys.executable, "-B", str(script), "--show-tools", *options],
                                        input="", capture_output=True, encoding="utf-8", check=True)
                self.assertEqual(json.loads(result.stdout), get_tool_definitions(include_history=bool(options)))
