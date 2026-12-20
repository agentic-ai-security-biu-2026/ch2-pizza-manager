import io
import tempfile
import unittest
from contextlib import closing, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from main import order_interactively
from catalog import CATALOG, get_menu, set_topping
from orders import checkout, get_cart, open_database, set_quantity
from pricing import cart_total


MENU = CATALOG["items"]


class MenuTests(unittest.TestCase):
    def test_catalog_is_complete_and_orderable(self):
        with closing(open_database(":memory:")) as db:
            self.assertEqual(get_menu(db), MENU)
            self.assertEqual(len({item["code"] for item in MENU}), len(MENU))
            for item in MENU:
                with self.subTest(code=item["code"]):
                    self.assertRegex(item["code"], r"^[a-z][a-z0-9_]*$")
                    for key in ("name", "category", "description"):
                        self.assertTrue(item[key].strip())
                    self.assertIs(type(item["price_agorot"]), int)
                    self.assertGreater(item["price_agorot"], 0)
                    set_quantity(db, "C001", item["code"], 1)
                    self.assertEqual(checkout(db, "C001")[1], item["price_agorot"])

    def test_reopen_adds_missing_items_and_preserves_local_prices(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.db"
            with closing(open_database(path)) as db, db:
                db.execute("DELETE FROM menu WHERE code = 'water'")
                db.execute("UPDATE menu SET price_agorot = 6500 WHERE code = 'pizza'")
                db.execute("INSERT INTO menu (code, name, price_agorot) VALUES ('special', 'Daily special', 1900)")
            with closing(open_database(path)) as db:
                menu = {item["code"]: item for item in get_menu(db)}
                self.assertIn("water", menu)
                self.assertEqual(menu["special"]["category"], "אחר")
                self.assertEqual(menu["pizza"]["price_agorot"], 6500)
                set_quantity(db, "C001", "pizza", 1)
                self.assertEqual(checkout(db, "C001")[1], 6500)

    def test_specialty_pizzas_stay_full_price_when_cart_changes(self):
        with closing(open_database(":memory:")) as db:
            set_quantity(db, "C001", "pizza", 2)
            set_quantity(db, "C001", "bianca", 2)
            set_quantity(db, "C001", "dip", 1)
            self.assertEqual(cart_total(get_cart(db, "C001")), 23000)
            set_quantity(db, "C001", "pizza", 1)
            self.assertEqual(checkout(db, "C001")[1], 20000)

    def test_browsing_menu_does_not_change_cart(self):
        commands = ["water 1", "menu", "info bianca", "info missing", "exit"]
        with closing(open_database(":memory:")) as db, redirect_stdout(io.StringIO()) as out:
            with patch("builtins.input", side_effect=commands):
                order_interactively(db)
            self.assertIn("פטריות צלויות", out.getvalue())
            self.assertIn("Unknown item", out.getvalue())
            self.assertEqual(cart_total(get_cart(db, "C001")), 800)

    def test_toppings_discount_and_receipt(self):
        with closing(open_database(":memory:")) as db:
            set_quantity(db, "C001", "pizza", 2)
            set_topping(db, "C001", "pizza", "olives", "full")
            set_topping(db, "C001", "pizza", "olives", "left")
            set_topping(db, "C001", "pizza", "mozzarella", "right")
            self.assertEqual(cart_total(get_cart(db, "C001")), 10800)
            set_quantity(db, "C001", "pizza", 1)
            order_id, total = checkout(db, "C001")
            self.assertEqual(total, 6900)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM cart_toppings").fetchone(), (0,))
            with db:
                db.execute("UPDATE toppings SET price_agorot = 2000")
            receipt = db.execute("""
                SELECT topping, side, unit_price_agorot FROM order_toppings
                WHERE order_id = ? ORDER BY topping
            """, (order_id,)).fetchall()
            self.assertEqual(receipt, [("mozzarella", "right", 500), ("olives", "left", 400)])

    def test_toppings_require_a_whole_pizza_in_this_cart(self):
        with closing(open_database(":memory:")) as db:
            set_quantity(db, "C001", "pizza", 1)
            set_quantity(db, "C002", "slice", 1)
            for code in ("pizza", "slice"):
                with self.assertRaises(ValueError):
                    set_topping(db, "C002", code, "olives", "full")
            for topping, side in [("missing", "full"), ("onion", "invalid")]:
                with self.assertRaises(ValueError):
                    set_topping(db, "C001", "pizza", topping, side)

    def test_all_toppings_can_be_ordered_and_removed_independently(self):
        with closing(open_database(":memory:")) as db:
            set_quantity(db, "C001", "bianca", 1)
            set_quantity(db, "C002", "bianca", 1)
            set_topping(db, "C002", "bianca", "onion", "full")
            choices = CATALOG["toppings"]
            self.assertEqual(len(choices), db.execute("SELECT COUNT(*) FROM toppings").fetchone()[0])
            for option in choices:
                set_topping(db, "C001", "bianca", option["code"], "full")
                self.assertEqual(cart_total(get_cart(db, "C001")), 6800 + option["price_agorot"])
                set_topping(db, "C001", "bianca", option["code"], "off")
            set_topping(db, "C001", "bianca", "olives", "left")
            set_quantity(db, "C001", "bianca", 0)
            set_quantity(db, "C001", "bianca", 1)
            self.assertEqual(cart_total(get_cart(db, "C001")), 6800)
            self.assertEqual(cart_total(get_cart(db, "C002")), 7600)

    def test_persistent_cart_uses_current_topping_prices(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "cart.db"
            with closing(open_database(path)) as db:
                set_quantity(db, "C001", "pizza", 1)
                set_topping(db, "C001", "pizza", "olives", "left")
            with closing(open_database(path)) as db:
                with db:
                    db.execute("UPDATE toppings SET price_agorot = 1200 WHERE code = 'olives'")
                self.assertEqual(checkout(db, "C001")[1], 6600)
                self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
