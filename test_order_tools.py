import unittest

from order_tools import run_tool
from orders import checkout, get_cart, open_database, set_quantity


class OrderToolTests(unittest.TestCase):
    def setUp(self):
        self.db = open_database(":memory:")
        self.addCleanup(self.db.close)

    def request(self, quantity, code="pizza"):
        return run_tool(self.db, "C001", {
            "tool": "set_quantity", "args": {"code": code, "quantity": quantity}
        })

    def test_quantity_replaces_previous_value_and_reprices_cart(self):
        set_quantity(self.db, "C002", "pizza", 3)
        other_cart = get_cart(self.db, "C002")
        for quantity, total in [(2, 9000), (2, 9000), (1, 6000), (0, 0)]:
            self.assertEqual(self.request(quantity), {
                "ok": True, "code": "pizza", "quantity": quantity, "total_agorot": total
            })
        self.assertEqual(get_cart(self.db, "C001"), [])
        self.assertEqual(get_cart(self.db, "C002"), other_cart)

    def test_result_includes_other_items_and_combo_discount(self):
        self.request(1, "personal")
        self.assertEqual(self.request(1, "cola")["total_agorot"], 3500)

    def test_invalid_requests_leave_cart_unchanged(self):
        self.request(1)
        before = get_cart(self.db, "C001")
        self.assertEqual(self.request(2, "missing"), {"ok": False, "error": "unknown_item"})
        for value in [-1, 1.5, True, "2", None, 2**63]:
            with self.subTest(value=value):
                self.assertFalse(self.request(value)["ok"])
        args = {"code": "pizza", "quantity": 2}
        for request in [None, {}, {"tool": "checkout", "args": args},
                        {"tool": "set_quantity", "args": args, "customer_id": "C002"}]:
            self.assertFalse(run_tool(self.db, "C001", request)["ok"])
        for invalid in [[], {"code": "pizza"}, {"code": None, "quantity": 2},
                        {**args, "customer_id": "C002"}, {**args, "total_agorot": 1}]:
            request = {"tool": "set_quantity", "args": invalid}
            self.assertFalse(run_tool(self.db, "C001", request)["ok"])
        self.assertEqual(get_cart(self.db, "C001"), before)
        self.assertEqual(get_cart(self.db, "C002"), [])


class OrderHistoryToolTests(unittest.TestCase):
    def setUp(self):
        self.db = open_database(":memory:")
        self.addCleanup(self.db.close)
        self.request = {"tool": "get_order_history", "args": {}}
        # Interleave customers so a missing filter or wrong ordering is visible.
        self.first = self.place_order("C001", "pizza", 1)
        self.noa = self.place_order("C002", "pizza", 2)
        self.latest = self.place_order("C001", "cola", 1)

    def place_order(self, customer_id, code, quantity):
        set_quantity(self.db, customer_id, code, quantity)
        order_id, total = checkout(self.db, customer_id)
        return {"id": order_id, "total_agorot": total}

    def test_same_request_returns_only_each_customers_orders_newest_first(self):
        for customer, expected in [("C001", [self.latest, self.first]), ("C002", [self.noa])]:
            with self.subTest(customer=customer):
                result = run_tool(self.db, customer, self.request)
                # Exact equality also rejects extra fields such as zone or address.
                self.assertEqual(result, {"ok": True, "orders": expected})

    def test_known_customer_without_orders_gets_empty_history(self):
        result = run_tool(self.db, "C003", self.request)
        self.assertEqual(result, {"ok": True, "orders": []})

    def test_history_rejects_extra_fields_without_changing_carts_or_orders(self):
        set_quantity(self.db, "C001", "pizza", 2)
        set_quantity(self.db, "C002", "cola", 1)
        before = list(self.db.iterdump())
        for request in [
            {**self.request, "customer_id": "C002"},
            {**self.request, "args": {"customer_id": "C002"}},
            {**self.request, "args": {"limit": 1}},
            {**self.request, "args": []},
            {"tool": "get_order_history"},
        ]:
            with self.subTest(request=request):
                result = run_tool(self.db, "C001", request)
                self.assertEqual(list(self.db.iterdump()), before)
                self.assertIs(result["ok"], False)
                self.assertNotIn("orders", result)
