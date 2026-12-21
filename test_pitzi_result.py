import json
import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import Mock, patch

from orders import get_cart
from pitzi_chat import PitziChat
from pitzi_demo import DemoSession, demo_database
from pitzi_llm import mock_completion, mock_model


ACTION = {"tool": "set_quantity", "args": {"code": "pizza", "quantity": 2}}
SUCCESS = {"ok": True, "code": "pizza", "quantity": 2, "total_agorot": 9375}
LOCAL = "Your cart has 2 family pizzas. Total ₪93.75."


class CartResultTests(unittest.TestCase):
    @patch("socket.socket", side_effect=AssertionError("Unexpected network access"))
    def test_two_model_rounds_one_real_cart_update(self, socket):
        with demo_database() as db:
            tool = Mock(wraps=DemoSession(db, "dana").call_tool)
            model = Mock(wraps=mock_model)
            chat = PitziChat(call_tool=tool, model=model, history_available=True)
            answer = chat.reply("Two family pizzas")
            self.assertEqual(answer, "Cart updated. You have 2 family pizzas. Total ₪90.00.")
            self.assertEqual(get_cart(db, "C001")[0].quantity, 2)
            self.assertEqual(get_cart(db, "C002"), [])
            tool.assert_called_once_with(ACTION)
            self.assertEqual(model.call_count, 2)
            self.assertEqual([m["role"] for m in chat.messages], ["user", "assistant"])
            self.assertNotIn("call_demo_", chat.reply("/messages"))
            socket.assert_not_called()

    def test_call_id_is_paired_and_extra_fields_stay_private(self):
        first = mock_completion(ACTION)
        first["choices"][0]["message"]["tool_calls"][0]["id"] = "call_57"
        model = Mock(side_effect=[first, mock_completion(content=LOCAL)])
        tool = Mock(return_value={**SUCCESS, "customer_id": "private-id", "debug": "private-debug"})
        chat = PitziChat(call_tool=tool, model=model, trace=True)
        trace = StringIO()
        with redirect_stdout(trace):
            self.assertEqual(chat.reply("Two family pizzas"), LOCAL)
        messages = model.call_args.args[0]
        self.assertEqual([m["role"] for m in messages], ["system", "user", "assistant", "tool"])
        call, = messages[-2]["tool_calls"]
        self.assertEqual(call["id"], "call_57")
        self.assertEqual(call["function"]["name"], ACTION["tool"])
        self.assertEqual(json.loads(call["function"]["arguments"]), ACTION["args"])
        self.assertEqual(messages[-1]["tool_call_id"], "call_57")
        self.assertEqual(json.loads(messages[-1]["content"]), SUCCESS)
        self.assertEqual(model.call_args.kwargs["tools"], [])
        self.assertNotIn("private-", trace.getvalue())
        self.assertIn("Verified final reply", trace.getvalue())
        tool.assert_called_once_with(ACTION)

    def test_tool_failure_overrules_invented_success(self):
        tool = Mock(return_value={"ok": False, "error": "Product unavailable"})
        model = Mock(side_effect=[mock_completion(ACTION),
                                  mock_completion(content="Great! I've added two family pizzas to your cart.")])
        chat = PitziChat(call_tool=tool, model=model)
        answer = chat.reply("Two family pizzas")
        self.assertIn("couldn't confirm", answer)
        self.assertNotIn("Great!", chat.reply("/messages"))
        self.assertEqual(json.loads(model.call_args.args[0][-1]["content"]), {"ok": False})
        self.assertIsNone(chat.state["last_action"])
        tool.assert_called_once_with(ACTION)

    def test_malformed_tool_reply_cannot_confirm_an_update(self):
        for raw in (None, [], {}, {**SUCCESS, "quantity": True}, {**SUCCESS, "quantity": 1},
                    {**SUCCESS, "code": "other"}, {**SUCCESS, "total_agorot": -1},
                    {**SUCCESS, "total_agorot": True}, {**SUCCESS, "ok": 1}):
            with self.subTest(raw=raw):
                model = Mock(wraps=mock_model)
                chat = PitziChat(call_tool=Mock(return_value=raw), model=model)
                self.assertIn("couldn't confirm", chat.reply("Two family pizzas"))
                self.assertEqual(json.loads(model.call_args.args[0][-1]["content"]), {"ok": False})

    def test_wrong_price_quantity_or_failed_final_round_uses_checkout_once(self):
        for last in (mock_completion(content="Your cart has 2 family pizzas. Total ₪1.00."),
                     mock_completion(content="Your cart has 1 family pizza. Total ₪93.75."),
                     mock_completion(content="Your order was placed!"),
                     mock_completion(ACTION), mock_completion(ACTION, ACTION), {}, TimeoutError()):
            with self.subTest(last=last):
                model = Mock(side_effect=[mock_completion(ACTION), last])
                tool = Mock(return_value=SUCCESS)
                chat = PitziChat(call_tool=tool, model=model)
                self.assertEqual(chat.reply("Two family pizzas"), LOCAL)
                self.assertEqual(chat.state["last_action"], "set_quantity")
                self.assertEqual(model.call_count, 2)
                tool.assert_called_once_with(ACTION)

    def test_blocked_or_unclear_proposals_end_after_one_model_round(self):
        for text in ("checkout", "Some pizza please", "Two family pizzas and show my orders"):
            with self.subTest(text=text):
                tool = Mock()
                model = Mock(wraps=mock_model)
                chat = PitziChat(call_tool=tool, model=model, history_available=True)
                chat.reply(text)
                model.assert_called_once()
                tool.assert_not_called()

    def test_history_is_rendered_locally_without_a_second_round(self):
        with demo_database() as db:
            model = Mock(wraps=mock_model)
            chat = PitziChat(call_tool=DemoSession(db, "dana").call_tool, model=model,
                             history_available=True)
            self.assertEqual(chat.reply("history"), "Order #1 — ₪60.00")
            model.assert_called_once()
