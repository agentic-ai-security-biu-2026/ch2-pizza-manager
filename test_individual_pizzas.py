import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from catalog import set_topping
from orders import checkout, get_cart, get_receipt, open_database, set_quantity
from order_service import OrderService


class IndividualPizzaTests(unittest.TestCase):
    def setUp(self):
        self.db = open_database(":memory:")
        self.addCleanup(self.db.close)
        set_quantity(self.db, "C001", "pizza", 2)

    def test_different_extras_and_saved_receipt(self):
        set_topping(self.db, "C001", "pizza", "olives", "left", unit=1)
        set_topping(self.db, "C001", "pizza", "corn", "full", unit=2)
        line, = get_cart(self.db, "C001")
        self.assertEqual([line.unit_total(i) for i in (1, 2)], [6400, 3800])
        oid, total = checkout(self.db, "C001")
        self.assertEqual(total, 10200)
        with self.db:
            self.db.execute("UPDATE toppings SET price_agorot=2000")
        extras = get_receipt(self.db, "C001", oid)["items"][0]["toppings"]
        self.assertEqual([(t["unit"], t["side"], t["unit_price_agorot"]) for t in extras],
                         [(1, "left", 400), (2, "full", 800)])

    def test_same_topping_independent_and_removed_unit_never_returns(self):
        for i, side in enumerate(("left", "right"), 1):
            set_topping(self.db, "C001", "pizza", "olives", side, unit=i)
        set_topping(self.db, "C001", "pizza", "olives", "off", unit=1)
        self.assertEqual([(t.unit, t.side) for t in get_cart(self.db, "C001")[0].toppings],
                         [(2, "right")])
        for count in (1, 3):
            set_quantity(self.db, "C001", "pizza", count)
        line, = get_cart(self.db, "C001")
        self.assertEqual(line.toppings, ())
        self.assertEqual(line.total, 15000)

    def test_scoped_unit_and_approval(self):
        service = OrderService(self.db, "demo")
        dana = service.start_demo_session("C001")
        noa = service.start_demo_session("C002")
        set_quantity(self.db, "C002", "pizza", 1)

        def change(session, unit):
            args = dict(code="pizza", topping="olives", side="left", unit=unit)
            return service.call("demo", {"tool": "set_topping", "args": args}, session=session)

        for unit in (0, -1, 3, True, "1", None):
            self.assertFalse(change(dana, unit)["ok"])
        self.assertFalse(change(noa, 2)["ok"])
        self.assertTrue(service.confirm(dana, service.review(dana)))
        self.assertTrue(change(dana, 2)["ok"])
        result = service.call("demo", {"tool": "checkout", "args": {}}, session=dana)
        self.assertFalse(result["ok"])
        self.assertEqual(get_cart(self.db, "C002")[0].toppings, ())

    def test_shared_v4_toppings_survive_upgrade_and_reopen(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "legacy.db"
            with closing(open_database(path)) as db:
                set_quantity(db, "C001", "pizza", 2)
                oid, _ = checkout(db, "C001")
                set_quantity(db, "C001", "pizza", 2)
                # Recreate the two legacy tables with their original column layout.
                db.executescript("""
                    DROP TABLE cart_toppings;
                    DROP TABLE order_toppings;
                    CREATE TABLE cart_toppings(customer_id, code, topping, side);
                    CREATE TABLE order_toppings(order_id, code, topping, name, side, unit_price_agorot);
                    INSERT INTO cart_toppings VALUES ('C001','pizza','olives','left');
                    INSERT INTO order_toppings VALUES (1,'pizza','olives','Original','left',400);
                    UPDATE orders SET total_agorot=9800;
                    PRAGMA user_version=4;
                """)
            for _ in range(2):
                with closing(open_database(path)) as db:
                    self.assertEqual(get_cart(db, "C001")[0].total, 9800)
                    saved = get_receipt(db, "C001", oid)
                    self.assertEqual(saved["total_agorot"], 9800)
                    self.assertEqual([e["unit"] for e in saved["items"][0]["toppings"]], [1, 2])
                    self.assertFalse(db.execute("PRAGMA foreign_key_check").fetchall())
