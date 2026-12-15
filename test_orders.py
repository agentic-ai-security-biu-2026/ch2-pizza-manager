import sqlite3
import tempfile
import unittest
from pathlib import Path

from orders import checkout, get_cart, open_database, set_quantity
from pricing import cart_total


class OrderTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "test.db"
        self.db = open_database(self.path)
        self.addCleanup(self.db.close)

    def test_removing_second_pizza_removes_discount_at_checkout(self):
        set_quantity(self.db, "C001", "pizza", 2)
        self.assertEqual(cart_total(get_cart(self.db, "C001")), 9000)
        set_quantity(self.db, "C001", "pizza", 1)
        self.assertEqual(cart_total(get_cart(self.db, "C001")), 6000)
        order_id, total = checkout(self.db, "C001")
        self.assertEqual(total, 6000)
        saved = self.db.execute(
            "SELECT quantity, discount_agorot FROM order_items WHERE order_id = ?",
            (order_id,),
        ).fetchone()
        self.assertEqual(saved, (1, 0))
        self.assertEqual(get_cart(self.db, "C001"), [])

    def test_discount_applies_once_and_only_to_family_pizzas(self):
        set_quantity(self.db, "C001", "pizza", 4)
        set_quantity(self.db, "C001", "cola", 2)
        self.assertEqual(cart_total(get_cart(self.db, "C001")), 23000)

    def test_cart_survives_reopening_and_checkout_uses_current_menu(self):
        set_quantity(self.db, "C001", "pizza", 2)
        self.db.close()
        self.db = open_database(self.path)
        self.addCleanup(self.db.close)
        self.assertEqual(cart_total(get_cart(self.db, "C001")), 9000)
        with self.db:
            self.db.execute("UPDATE menu SET price_agorot = 7000 WHERE code = 'pizza'")
        _, total = checkout(self.db, "C001")
        self.assertEqual(total, 10500)

    def test_checking_out_one_cart_preserves_the_other_cart(self):
        set_quantity(self.db, "C001", "pizza", 1)
        set_quantity(self.db, "C002", "garlic", 1)
        checkout(self.db, "C001")
        self.assertEqual(cart_total(get_cart(self.db, "C002")), 1500)

    def test_invalid_input_and_empty_checkout(self):
        for code, quantity in [("pizza", -1), ("pizza", 1.5), ("unknown", 1)]:
            with self.assertRaises(ValueError):
                set_quantity(self.db, "C001", code, quantity)
        set_quantity(self.db, "C001", "pizza", 1)
        set_quantity(self.db, "C001", "pizza", 0)
        with self.assertRaises(ValueError):
            checkout(self.db, "C001")

    def test_failed_checkout_keeps_cart_and_rolls_back_order(self):
        set_quantity(self.db, "C001", "pizza", 2)
        self.db.execute("""
            CREATE TRIGGER fail_save BEFORE INSERT ON order_items
            BEGIN SELECT RAISE(ABORT, 'Simulated write failure'); END
        """)
        with self.assertRaises(sqlite3.IntegrityError):
            checkout(self.db, "C001")
        self.assertEqual(cart_total(get_cart(self.db, "C001")), 9000)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM orders").fetchone()[0], 0)
