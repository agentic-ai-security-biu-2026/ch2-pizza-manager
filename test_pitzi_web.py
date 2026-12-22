"""Use the real loopback handler with a temporary database and offline planner."""

from contextlib import ExitStack
import json
import unittest
from http.client import HTTPConnection
from http.server import HTTPServer
from unittest.mock import patch

from orders import order_history
from pitzi_demo import demo_database
from pitzi_web import presentation


class PresentationTests(unittest.TestCase):
    docker = False

    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.db = stack.enter_context(demo_database())
        self.server = stack.enter_context(HTTPServer(
            ("127.0.0.1", 0), presentation(self.db, docker=self.docker)))
        self.server.timeout = 3
        self.host = f"127.0.0.1:{self.server.server_port}"
        self.server.server_name_local = self.host

    def post(self, value, path="/chat", origin=None, expected=200):
        client = HTTPConnection(self.host, timeout=10)
        try:
            client.request("POST", path, json.dumps(value), {
                "Content-Type": "application/json", "Origin": origin or "http://" + self.host})
            self.server.handle_request()
            response = client.getresponse()
            self.assertEqual(response.status, expected)
            if expected == 200:
                return json.loads(response.read())
        finally:
            client.close()

    def test_chat_cannot_order_but_customer_can_confirm_once(self):
        self.assertIsNone(self.post("")["review_id"])
        self.assertEqual(self.post("Two family pizzas")["total"], 9000)
        cart = self.post("Just one")
        self.assertEqual((cart["quantity"], cart["total"]), (1, 6000))
        review = self.post("checkout")
        self.assertIn("cannot place orders", review["messages"][-1]["content"])
        self.assertEqual(len(order_history(self.db, "C001")), 1)
        ref = review["review_id"]
        result = self.post(ref, "/confirm")
        self.assertEqual(result["receipt"], {"ok": True, "id": 3, "total_agorot": 6000})
        self.assertEqual(result["quantity"], 0)
        self.assertIsNone(result["review_id"])
        self.assertFalse(self.post(ref, "/confirm")["receipt"]["ok"])
        self.assertEqual(len(order_history(self.db, "C001")), 2)
        history = self.post("history")["messages"][-1]["content"]
        self.assertIn("Order #3", history)
        self.assertNotIn("Order #2", history)

    def test_stale_review_and_changed_price_require_new_confirmation(self):
        old = self.post("Two family pizzas")["review_id"]
        self.post("Just one")
        changed = self.post(old, "/confirm")
        self.assertFalse(changed["receipt"]["ok"])
        with self.db:
            self.db.execute("UPDATE menu SET price_agorot = 7000 WHERE code = 'pizza'")
        updated = self.post(changed["review_id"], "/confirm")
        self.assertFalse(updated["receipt"]["ok"])
        self.assertEqual(updated["total"], 7000)
        self.assertEqual(len(order_history(self.db, "C001")), 1)

    def test_confirmation_checks_origin_and_does_not_accept_a_cart(self):
        ref = self.post("One family pizza")["review_id"]
        self.post(ref, "/confirm", origin="http://example.invalid", expected=403)
        self.post({"total": 1}, "/confirm", expected=400)
        self.assertEqual(len(order_history(self.db, "C001")), 1)

    def test_service_denial_does_not_fall_back_to_direct_database_access(self):
        with patch("order_service.OrderService.call", return_value={"ok": False}) as call:
            self.assertEqual(self.post("Two family pizzas")["quantity"], 0)
            history = self.post("history")["messages"][-1]["content"]
            self.assertNotIn("Order #1", history)
            self.assertEqual([c.args[1]["tool"] for c in call.call_args_list],
                             ["set_quantity", "get_order_history"])
