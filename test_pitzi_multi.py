"""End-to-end order proposals, without Internet access or real credentials."""

from contextlib import ExitStack
import json
import unittest
from unittest.mock import Mock

from order_service import OrderService
from pitzi_chat import PitziChat
from pitzi_demo import DemoSession, demo_database
from pitzi_menu import MenuChat
from pitzi_nebius import filter_order
from pitzi_policy import allowed_menu_change
from pitzi_tools import menu_tools, order_hints


def batch(*items):
    return {"tool": "set_quantities", "args": {
        "items": [{"code": code, "quantity": count} for code, count in items]}}


def completion(request):
    call = {"id": "demo", "type": "function", "function": {
        "name": request["tool"], "arguments": json.dumps(request["args"])}}
    return json.dumps({"choices": [{"finish_reason": "tool_calls",
                       "message": {"role": "assistant", "tool_calls": [call]}}]})


class MultiItemTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        db = stack.enter_context(demo_database())
        self.owner = DemoSession(db, "dana")
        self.other = DemoSession(db, "noa")
        self.service = OrderService(db, "local-demo")
        self.token = self.service.start_demo_session("C001")
        self.names = {i["code"]: i["name"] for i in self.owner.catalog()["menu"]}
        self.model = Mock()
        self.chat = MenuChat(self.owner, PitziChat(self.owner.call_tool, separate_agent=True), self.model)

    def service_call(self, request):
        return self.service.call("local-demo", request, session=self.token)

    def test_unknown_last_item_rolls_back_removal_and_toppings(self):
        self.assertTrue(self.service_call(batch(("pizza", 2)))["ok"])
        self.owner.customize("pizza", "olives", "left")
        initial = self.owner.review()
        bad = batch(("pizza", 0), ("cola", 2), ("missing", 1))
        self.assertFalse(self.service_call(bad)["ok"])
        self.assertEqual(self.owner.review(), initial)
        self.assertEqual(self.other.review(), ([], 0))

    def test_service_and_policy_reject_invalid_batches(self):
        extra = batch(("pizza", 1))
        extra["args"]["items"][0]["price"] = 1
        for request in [batch(), extra, batch(("cola", False)), batch(("pizza", 21)),
                        batch(("cola", 2), ("cola", 3)), batch(("pizza", -1)),
                        batch(*[(code, 1) for code in list(self.names)[:9]]),
                        {"tool": "set_quantities", "args": {"items": [None]}},
                        {"tool": "set_quantities", "args": {"customer_id": "C002", "items": []}}]:
            self.assertFalse(allowed_menu_change(request, self.names))
            self.assertFalse(self.service_call(request)["ok"])
        valid = batch(("pizza", 1), ("cola", 1))
        self.assertFalse(self.service.call("local-demo", valid)["ok"])
        self.assertFalse(self.service.call("other", valid, session=self.token)["ok"])
        self.assertEqual(self.owner.review(), ([], 0))

    def test_success_invalidates_previous_approval_even_if_restored(self):
        first = batch(("personal", 1), ("cola", 1))
        self.assertEqual(self.service_call(first)["total_agorot"], 3500)
        self.assertTrue(self.service.confirm(self.token, self.service.review(self.token)))
        self.service_call(batch(("personal", 2), ("cola", 1)))
        self.service_call(first)
        self.assertFalse(self.service_call({"tool": "checkout", "args": {}})["ok"])
        self.assertEqual(self.other.review(), ([], 0))

    def test_mismatch_including_omissions_has_no_effect(self):
        for wrong in [batch(("pizza", 2)), batch(("pizza", 1), ("cola", 1)),
                      batch(("pizza", 2), ("cola", 1), ("garlic", 1)),
                      {"tool": "checkout", "args": {}}]:
            self.model.complete.return_value = completion(wrong)
            self.chat.reply("I'm craving two family pizzas and one Coke tonight")
            self.assertIsNone(self.chat.suggestion)
            self.assertEqual(self.owner.review(), ([], 0))

    def test_real_connector_contract_and_one_approval(self):
        schema = menu_tools(self.names)[0]["function"]
        self.assertEqual(schema["name"], "set_quantities")
        self.assertEqual(schema["parameters"]["required"], ["items"])
        self.model.complete.return_value = completion(batch(("garlic", 1), ("cola", 1), ("pizza", 2)))
        answer = self.chat.reply("Hey Pitzi, I'm craving two family pizzas, a Coke and garlic bread tonight please")
        self.assertIn("2 × Family Margherita", answer)
        self.assertIn("1 × Garlic Bread", answer)
        self.assertEqual(self.owner.review(), ([], 0))
        self.assertIn("₪115.00", self.chat.reply("apply change"))
        self.assertIn("No pending", self.chat.reply("apply change"))
        self.model.complete.assert_called_once()

    def test_no_remote_request_for_sensitive_or_ambiguous_text(self):
        for text in ["name: Dana, 2 pizzas and 1 cola", "1 pizza for 050-1234567",
                     "hi dana@example.com 2 cola", "2 pizzas and my address is 3 Apple Street",
                     "Do not add two pizzas and a coke", "What is the price of pizza and cola?",
                     "2 pizzas and a burger", "one pizza or 2 colas", "21 pizzas and a Coke",
                     "2 pizzas and 1 pizza", "just one", "one coke and a cola"]:
            self.chat.reply(text)
            self.assertIsNone(self.chat.suggestion)
        self.model.complete.assert_not_called()

    def test_flexible_phrasing_redaction_and_compound_names(self):
        text = filter_order("hey jane please grab two cokes and one tiramisu", self.names)
        self.assertNotIn("jane", text)
        cases = [
            ("a couple of family pizzas plus three cans of coke", {"pizza": 2, "cola": 3}),
            ("one pesto and tomato pizza and 2 colas", {"pesto": 1, "cola": 2}),
            ("two four cheese pizzas and a coke zero", {"four": 2, "zero": 1}),
            ("remove pizza and cola", {"pizza": 0, "cola": 0}),
            ("remove pizza and add one garlic bread", {"pizza": 0, "garlic": 1}),
            ("four pizzas and one coke", {"pizza": 4, "cola": 1}),
        ]
        for phrase, expected in cases:
            self.assertEqual(order_hints(filter_order(phrase, self.names), self.names, None), expected)
