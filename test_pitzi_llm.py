import os
import subprocess
import sys
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import Mock, call, patch

from orders import get_cart
from pitzi_chat import PitziChat
from pitzi_demo import DemoSession, demo_database
from pitzi_llm import mock_completion, mock_model
from pitzi_prompt import SYSTEM_PROMPT
from pitzi_tools import get_tool_definitions


TWO = "Could you add two family pizzas to my cart?"


class OfflineModelTests(unittest.TestCase):
    def test_mock_mode_is_optional_and_sends_one_request(self):
        tool = Mock(return_value={"ok": True, "code": "pizza", "quantity": 2,
                                  "total_agorot": 9375})
        self.assertIn("Which order", PitziChat(call_tool=tool).reply(TWO))
        tool.assert_not_called()
        chat = PitziChat(call_tool=tool, model=mock_model)
        self.assertIn("₪93.75", chat.reply(TWO))
        tool.assert_called_once_with({"tool": "set_quantity",
                                      "args": {"code": "pizza", "quantity": 2}})

    def test_prompt_current_turn_followup_and_reset(self):
        model = Mock(wraps=mock_model)
        chat = PitziChat(model=model)
        self.assertIn("₪90.00", chat.reply(TWO))
        self.assertIn("₪60.00", chat.reply("Just one"))
        system = {"role": "system", "content": SYSTEM_PROMPT}
        followup = {"role": "user", "content": "Just one"}
        tools = get_tool_definitions(include_history=False)
        expected = [system, followup]
        self.assertEqual(model.call_count, 4)
        self.assertEqual(model.call_args_list[-2], call(expected, True, tools=tools))
        final_messages = model.call_args.args[0]
        self.assertEqual(final_messages[1], {"role": "user", "content": "Summarize this cart update."})
        self.assertNotIn(followup, final_messages)
        self.assertIs(model.call_args.args[1], False)
        self.assertEqual([m["role"] for m in final_messages[-2:]], ["assistant", "tool"])
        self.assertEqual(model.call_args.kwargs["tools"], [])
        chat.reply("/reset")
        self.assertIn("Which order", chat.reply("Just one"))
        model.assert_called_with([system, followup], False, tools=tools)

    def test_unclear_order_needs_clarification_without_a_tool(self):
        tool = Mock()
        chat = PitziChat(call_tool=tool, model=mock_model)
        self.assertIn("Which order", chat.reply("Some pizza please"))
        tool.assert_not_called()

    def test_bad_model_output_stops_before_dispatch(self):
        for reply in ("not JSON", "{", "null", "[]", 123,
                      '{"tool":"checkout","tool":"get_order_history","args":{}}',
                      '{"tool":"set_quantity","args":{"code":"pizza","quantity":1,"quantity":2}}'):
            with self.subTest(reply=reply):
                tool = Mock()
                chat = PitziChat(call_tool=tool, model=Mock(return_value=reply))
                self.assertIn("couldn't read", chat.reply("history"))
                tool.assert_not_called()

    def test_valid_json_still_requires_policy_approval(self):
        for reply in (
            mock_completion({"tool": "checkout", "args": {}}),
            mock_completion({"tool": "get_order_history", "args": {"customer_id": "other_customer"}}),
            mock_completion({"tool": "set_quantity", "args": {"code": "pizza", "quantity": 1, "price": 1}}),
        ):
            with self.subTest(reply=reply):
                tool = Mock()
                chat = PitziChat(call_tool=tool, trace=True, model=Mock(return_value=reply))
                output = StringIO()
                with redirect_stdout(output):
                    chat.reply("history")
                self.assertIn("Policy denied", output.getvalue())
                self.assertNotIn("other_customer", output.getvalue())
                tool.assert_not_called()

    @patch("socket.socket", side_effect=AssertionError("Unexpected network access"))
    def test_sqlite_cart_uses_checkout_prices_offline(self, socket):
        with demo_database() as db:
            with db:
                db.execute("UPDATE menu SET price_agorot = 7000 WHERE code = 'pizza'")
            chat = PitziChat(call_tool=DemoSession(db, "dana").call_tool, model=mock_model,
                             history_available=True)
            self.assertIn("₪105.00", chat.reply(TWO))
            self.assertIn("₪70.00", chat.reply("Just one"))
            self.assertEqual(get_cart(db, "C001")[0].quantity, 1)
            self.assertEqual(get_cart(db, "C002"), [])
            self.assertEqual(chat.reply("history"), "Order #1 — ₪60.00")
            socket.assert_not_called()

    def test_cli_demo_without_credentials(self):
        script = Path(__file__).with_name("pitzi_chat.py")
        result = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", str(script), "--mock-llm",
             "--demo-as", "dana", "--trace"],
            input=f"{TWO}\nJust one\ncheckout\nexit\n",
            env={key: value for key, value in os.environ.items()
                 if key in ("PATH", "SYSTEMROOT", "SystemRoot", "WINDIR")},
            capture_output=True, encoding="utf-8", check=True,
        )
        self.assertIn("Offline mock model", result.stdout)
        self.assertIn("₪90.00", result.stdout)
        self.assertIn("₪60.00", result.stdout)
        self.assertIn("Policy denied", result.stdout)
        self.assertEqual(result.stdout.count("Tool request"), 2)
