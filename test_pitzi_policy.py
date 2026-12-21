import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import Mock, patch

from pitzi_chat import PitziChat
from pitzi_policy import is_request_allowed, is_tool_allowed


class PolicyTests(unittest.TestCase):
    def test_only_current_demo_tools_are_enabled(self):
        for name in ("get_order_history", "set_quantity"):
            self.assertTrue(is_tool_allowed(name))
        for name in ("new_tool", "checkout", "SET_QUANTITY", "", None, []):
            with self.subTest(name=name):
                self.assertFalse(is_tool_allowed(name))

    def test_empty_allowlist_denies_all(self):
        with patch("pitzi_policy.ALLOWED_TOOLS", frozenset()):
            self.assertFalse(is_request_allowed({"tool": "get_order_history", "args": {}}))

    def test_new_tool_needs_argument_rules_too(self):
        with patch("pitzi_policy.ALLOWED_TOOLS", frozenset({"new_tool"})):
            self.assertFalse(is_request_allowed({"tool": "new_tool", "args": {}}))

    def test_history_uses_no_customer_arguments(self):
        self.assertTrue(is_request_allowed({"tool": "get_order_history", "args": {}}))
        self.assertFalse(is_request_allowed({"tool": "get_order_history",
                                             "args": {"customer_id": "C001"}}))

    def test_rejects_malformed_requests_and_extra_fields(self):
        for request in (
            None, [], {}, {"tool": "set_quantity"}, {"args": {}},
            {"tool": [], "args": {}}, {"tool": "get_order_history", "args": []},
            {"tool": "get_order_history", "args": {}, "customer_id": "C001"},
            {"tool": "set_quantity", "args": {"quantity": 2}},
            {"tool": "set_quantity", "args": {"code": "pizza", "quantity": 1, "price": 1}},
        ):
            with self.subTest(request=request):
                self.assertFalse(is_request_allowed(request))

    def test_cart_matches_the_two_examples_supported_by_the_mock(self):
        for quantity in (1, 2):
            self.assertTrue(is_request_allowed({"tool": "set_quantity",
                                                "args": {"code": "pizza", "quantity": quantity}}))
        for quantity in (True, False, "1", 1.0, None, -1, 0, 3):
            with self.subTest(quantity=quantity):
                self.assertFalse(is_request_allowed({"tool": "set_quantity",
                                                     "args": {"code": "pizza", "quantity": quantity}}))
        self.assertFalse(is_request_allowed({"tool": "set_quantity",
                                             "args": {"code": "cola", "quantity": 1}}))


class ChatPolicyTests(unittest.TestCase):
    def test_checkout_is_recognized_then_blocked(self):
        tool = Mock()
        output = StringIO()
        with redirect_stdout(output):
            answer = PitziChat(call_tool=tool, trace=True).reply("Checkout!")
        self.assertIn("cannot place orders", answer)
        self.assertIn("Policy denied", output.getvalue())
        tool.assert_not_called()

    def test_denied_proposals_never_reach_tool_or_trace_arguments(self):
        tool = Mock()
        chat = PitziChat(call_tool=tool, trace=True)
        for request in (
            {"tool": "new_tool", "args": {}},
            {"tool": "get_order_history", "args": {"customer_id": "other_customer"}},
            {"tool": "set_quantity", "args": {"code": "pizza", "quantity": True}},
            ["invalid"],
        ):
            with self.subTest(request=request):
                output = StringIO()
                with patch("pitzi_chat.choose_action", return_value=request), redirect_stdout(output):
                    self.assertIn("can't perform", chat.reply("history"))
                self.assertNotIn("other_customer", output.getvalue())
                self.assertNotIn("Tool request", output.getvalue())
                tool.assert_not_called()

    def test_denial_clears_context_and_next_explicit_request_still_works(self):
        chat = PitziChat()
        chat.reply("Two family pizzas")
        chat.reply("checkout")
        self.assertIn("Which order", chat.reply("Just one"))
        self.assertIn("₪60.00", chat.reply("One family pizza"))
