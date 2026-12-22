import unittest

from order_service import OrderService
from orders import get_receipt, open_database


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.db = open_database(":memory:")
        self.addCleanup(self.db.close)
        self.key = "demo-service"
        self.service = OrderService(self.db, self.key)
        self.dana = self.service.start_demo_session("C001")
        self.noa = self.service.start_demo_session("C002")

    def call(self, session, tool, /, **args):
        return self.service.call(self.key, {"tool": tool, "args": args}, session=session)

    def cart(self, token, count):
        return self.call(token, "set_quantity", code="pizza", quantity=count)

    def approve(self, token):
        self.assertTrue(self.service.confirm(token, self.service.review(token)))

    def test_key_and_session_are_distinct(self):
        req = {"tool": "get_menu", "args": {}}
        self.assertTrue(self.service.call(self.key, req)["menu"])
        for key in [None, "", "wrong", self.dana]:
            self.assertFalse(self.service.call(key, req, session=self.dana)["ok"])
        for token in [None, "C001", self.key, "unknown", []]:
            self.assertFalse(self.cart(token, 1)["ok"])
            self.assertFalse(self.call(token, "get_order_history")["ok"])
        with self.assertRaises(ValueError):
            self.service.start_demo_session("C999")

    def test_no_request_selects_a_customer(self):
        before = list(self.db.iterdump())
        for session in (None, self.dana):
            for field in ("customer_id", "session"):
                for value in ("C002", self.noa):
                    req = {"tool": "get_order_history", "args": {}, field: value}
                    self.assertFalse(self.service.call(self.key, req, session=session)["ok"])
                    self.assertFalse(self.call(session, "get_order_history", **{field: value})["ok"])
        self.assertEqual(before, list(self.db.iterdump()))

    def test_only_owner_reads_address_and_history(self):
        self.cart(self.noa, 2)
        self.approve(self.noa)
        oid = self.call(self.noa, "checkout")["id"]
        address = self.call(self.noa, "get_delivery_address", order_id=oid)
        self.assertEqual(address, {"ok": True, "address": "20 Pasta Street"})
        for token in [None, self.dana]:
            self.assertEqual(self.call(token, "get_delivery_address", order_id=oid),
                             {"ok": False, "error": "forbidden"})
        self.assertEqual(self.call(self.dana, "get_order_history")["orders"], [])
        self.assertEqual(self.call(self.noa, "get_order_history")["orders"],
                         [{"id": oid, "total_agorot": 9000}])

    def test_confirmed_checkout_uses_server_price_once(self):
        self.assertEqual(self.cart(self.dana, 2)["total_agorot"], 9000)
        self.assertEqual(self.cart(self.dana, 1)["total_agorot"], 6000)
        self.assertFalse(self.call(self.dana, "checkout", confirmed=True)["ok"])
        self.assertFalse(self.call(self.dana, "checkout")["ok"])
        self.approve(self.dana)
        before = list(self.db.iterdump())
        for token in [None, self.dana]:
            for tool in ["checkout", "set_quantity"]:
                args = {"code": "pizza", "quantity": 1} if tool == "set_quantity" else {}
                self.assertFalse(self.call(token, tool, total_agorot=1, **args)["ok"])
        self.assertEqual(before, list(self.db.iterdump()))
        saved = self.call(self.dana, "checkout")
        self.assertEqual(get_receipt(self.db, "C001", saved["id"])["total_agorot"], 6000)
        self.assertFalse(self.call(self.dana, "checkout")["ok"])

    def test_approval_is_bound_to_session_contents_and_price(self):
        self.cart(self.dana, 1)
        old = self.service.review(self.dana)
        self.approve(self.dana)
        other = self.service.start_demo_session("C001")
        self.assertFalse(self.call(other, "checkout")["ok"])
        self.cart(other, 2)
        self.assertFalse(self.service.confirm(self.dana, old))
        self.assertFalse(self.call(self.dana, "checkout")["ok"])
        self.approve(self.dana)
        with self.db:
            self.db.execute("UPDATE menu SET price_agorot=7000 WHERE code='pizza'")
        self.assertFalse(self.call(self.dana, "checkout")["ok"])
        self.assertEqual(self.service.review(self.dana)[1], 10500)
