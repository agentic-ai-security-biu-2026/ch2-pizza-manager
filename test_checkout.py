import io
import tempfile
import unittest
from contextlib import closing, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from catalog import set_topping
from main import order_interactively
from orders import checkout, get_cart, get_receipt, open_database, order_history, set_quantity
from pricing import CartLine, quote


class CheckoutTests(unittest.TestCase):
    def setUp(self):
        self.db = open_database(":memory:")
        self.addCleanup(self.db.close)

    def add(self, code, count=1, customer="C001"):
        set_quantity(self.db, customer, code, count)

    def test_pair_deal_counts_each_can_and_pizza_only_once(self):
        self.add("personal", 2)
        self.add("cola")
        self.add("orange")
        self.add("zero")
        self.add("cola_xl")
        self.assertEqual(quote(get_cart(self.db, "C001")).total, 9500)
        self.add("personal", 1)
        self.assertEqual(checkout(self.db, "C001")[1], 7000)

    def test_coupon_recomputed_after_changes(self):
        self.add("pizza", 2)
        self.add("cola")
        self.assertEqual(quote(get_cart(self.db, "C001"), "city", "bella10").total, 10200)
        self.add("pizza", 1)
        order_id, total = checkout(self.db, "C001", zone="city", coupon="BELLA10")
        self.assertEqual(total, 8200)
        self.assertIsNone(get_receipt(self.db, "C001", order_id)["coupon"])

    def test_free_delivery_stays_free_with_coupon(self):
        for price, fee in [(14999, 2000), (15000, 0)]:
            bill = quote([CartLine("special", "Chef", price, 1)], "outer", "BELLA10")
            self.assertEqual(bill.delivery_fee, fee)
            self.assertEqual(bill.total, price + fee - 1000)

    def test_minimum_invalid_inputs_and_pickup(self):
        self.add("personal")
        for kwargs in [dict(zone="outer"), dict(zone="city"), dict(zone="unknown"), dict(coupon="wrong")]:
            with self.assertRaises(ValueError):
                checkout(self.db, "C001", **kwargs)
        self.assertFalse(order_history(self.db, "C001"))
        oid, total = checkout(self.db, "C001", zone="pickup", delivery_address="Ignored")
        self.assertEqual(total, 3000)
        self.assertIsNone(get_receipt(self.db, "C001", oid)["delivery_address"])

    def test_delivery_minimum_exactly(self):
        self.add("cola", 5)
        self.assertEqual(checkout(self.db, "C001", zone="city")[1], 6200)
        self.add("cola", 8)
        self.assertEqual(checkout(self.db, "C001", zone="outer")[1], 10000)

    def test_customer_history_and_receipt_ownership(self):
        self.add("pizza")
        first, _ = checkout(self.db, "C001")
        self.add("water", customer="C002")
        other, _ = checkout(self.db, "C002")
        self.add("cola")
        last, _ = checkout(self.db, "C001")
        history = order_history(self.db, "C001")
        self.assertEqual([r["id"] for r in history], [last, first])
        self.assertNotIn("delivery_address", history[0].keys())
        for oid in [other, 999]:
            with self.assertRaisesRegex(ValueError, "Order not found"):
                get_receipt(self.db, "C001", oid)

    def test_receipt_persists_even_if_catalog_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "demo.db"
            with closing(open_database(path)) as db:
                for code, qty in (("pizza", 2), ("personal", 1), ("zero", 1)):
                    set_quantity(db, "C001", code, qty)
                set_topping(db, "C001", "pizza", "olives", "left")
                oid, total = checkout(db, "C001", zone="city", coupon="BELLA10")
                self.assertEqual(total, 13500)
                receipt = get_receipt(db, "C001", oid)
                self.assertEqual(receipt["combo_discount"], 500)
                self.assertEqual(receipt["coupon_discount"], 1000)
                self.assertEqual(receipt["delivery_fee"], 1200)
                self.assertEqual(receipt["items"][1]["toppings"][0]["side"], "left")
                with db:
                    db.execute("UPDATE menu SET name = 'updated', price_agorot = 300")
                    db.execute("UPDATE toppings SET price_agorot = 200")
            with closing(open_database(path)) as db:
                self.assertEqual(receipt, get_receipt(db, "C001", oid))
                self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_cli_preserves_case_and_resets_options(self):
        commands = ["deals", "delivery city 7 Pine St", "pizza 2", "cola 1",
                    "coupon bella10", "checkout", "history", "receipt 1",
                    "pizza 2", "cola 1", "checkout", "exit"]
        with patch("builtins.input", side_effect=commands), redirect_stdout(io.StringIO()) as output:
            order_interactively(self.db)
        self.assertIn("Deliver to 7 Pine St", output.getvalue())
        self.assertIn("Order #1 saved for ₪102.00", output.getvalue())
        self.assertIn("Order #2 saved for ₪100.00", output.getvalue())
        self.assertEqual(get_receipt(self.db, "C001", 1)["delivery_address"], "7 Pine St")
