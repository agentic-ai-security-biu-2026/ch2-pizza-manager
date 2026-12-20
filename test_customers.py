import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from orders import checkout, open_database, set_quantity


class CustomerTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "test.db"

    def test_all_three_profiles_are_seeded_and_edits_survive_reopening(self):
        with closing(open_database(self.path)) as db:
            profiles = db.execute("""
                SELECT customer_id, full_name, phone, email, default_address
                FROM customers ORDER BY customer_id
            """).fetchall()
            self.assertEqual(profiles, [
                ("C001", "Dana Cohen", "050-0000001", "dana@example.com", "10 Pizza Street"),
                ("C002", "Noa Levi", "050-0000002", "noa@example.com", "20 Pasta Street"),
                ("C003", "Maya Green", "050-0000003", "maya@example.com", "30 Cheese Street"),
            ])
            with db:
                db.execute("UPDATE customers SET full_name = 'Dana C.' WHERE customer_id = 'C001'")
        with closing(open_database(self.path)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM customers").fetchone()[0], 3)
            name = db.execute("SELECT full_name FROM customers WHERE customer_id = 'C001'")
            self.assertEqual(name.fetchone()[0], "Dana C.")

    def test_both_foreign_keys_require_a_known_customer(self):
        with closing(open_database(self.path)) as db:
            with self.assertRaises(sqlite3.IntegrityError):
                set_quantity(db, "C999", "pizza", 1)
            with self.assertRaises(sqlite3.IntegrityError), db:
                db.execute("INSERT INTO orders (customer_id, total_agorot) VALUES ('C999', 6000)")

    def test_default_address_is_saved_at_checkout(self):
        with closing(open_database(self.path)) as db:
            set_quantity(db, "C002", "pizza", 1)
            first, _ = checkout(db, "C002")
            with db:
                db.execute("UPDATE customers SET default_address = '12 Oven Road' "
                           "WHERE customer_id = 'C002'")
            set_quantity(db, "C002", "cola", 1)
            second, _ = checkout(db, "C002")
            rows = db.execute("SELECT id, delivery_address FROM orders ORDER BY id").fetchall()
            self.assertEqual(rows, [(first, "20 Pasta Street"), (second, "12 Oven Road")])

    def test_one_time_address_does_not_change_the_profile(self):
        with closing(open_database(self.path)) as db:
            set_quantity(db, "C003", "garlic", 2)
            with self.assertRaises(ValueError):
                checkout(db, "C003", delivery_address="  ")
            checkout(db, "C003", delivery_address="5 Basil Street")
            addresses = db.execute("""
                SELECT delivery_address, default_address
                FROM orders JOIN customers USING (customer_id)
            """).fetchall()
            self.assertEqual(addresses, [("5 Basil Street", "30 Cheese Street")])

    def make_legacy_database(self):
        # The original four tables had free-form customer IDs and no addresses.
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript("""
                CREATE TABLE menu (code TEXT PRIMARY KEY, name TEXT, price_agorot INTEGER);
                CREATE TABLE cart_items (
                    customer_id TEXT, code TEXT REFERENCES menu(code), quantity INTEGER,
                    PRIMARY KEY (customer_id, code)
                );
                CREATE TABLE orders (
                    id INTEGER PRIMARY KEY, customer_id TEXT, total_agorot INTEGER, placed_at TEXT
                );
                CREATE TABLE order_items (
                    order_id INTEGER REFERENCES orders(id), code TEXT, quantity INTEGER,
                    unit_price_agorot INTEGER, discount_agorot INTEGER, PRIMARY KEY (order_id, code)
                );
                INSERT INTO menu VALUES ('pizza', 'Family pizza', 7000);
                INSERT INTO cart_items VALUES ('noa', 'pizza', 1), ('maya', 'pizza', 2);
                INSERT INTO orders VALUES (42, 'dana', 9000, '2026-12-14 12:00:00');
                INSERT INTO order_items VALUES (42, 'pizza', 2, 6000, 3000);
            """)

    def test_old_database_keeps_order_history_carts_and_local_menu(self):
        self.make_legacy_database()
        with closing(open_database(self.path)) as db:
            saved = db.execute("""
                SELECT id, customer_id, total_agorot, placed_at, delivery_address, zone,
                       delivery_fee, combo_discount, coupon, coupon_discount FROM orders
            """).fetchall()
            self.assertEqual(saved, [(42, "C001", 9000, "2026-12-14 12:00:00", None,
                                      "legacy", 0, 0, None, 0)])
            items = db.execute("""
                SELECT order_id, code, quantity, unit_price_agorot, discount_agorot, name
                FROM order_items
            """).fetchall()
            self.assertEqual(items, [(42, "pizza", 2, 6000, 3000, None)])
            self.assertEqual(db.execute("SELECT * FROM cart_items ORDER BY customer_id").fetchall(),
                             [("C002", "pizza", 1), ("C003", "pizza", 2)])
            self.assertEqual(checkout(db, "C002"), (43, 7000))
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_unknown_legacy_customer_rolls_back_the_entire_upgrade(self):
        self.make_legacy_database()
        with closing(sqlite3.connect(self.path)) as db:
            with db:
                db.execute("UPDATE cart_items SET customer_id = 'unknown' WHERE customer_id = 'noa'")
            before = list(db.iterdump())
        with self.assertRaises(sqlite3.IntegrityError):
            open_database(self.path)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(list(db.iterdump()), before)
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 0)
