"""SQLite storage for the local Pizza Bella demo."""

import json
import sqlite3
from pathlib import Path

from catalog import write_topping, seed_catalog, upgrade_catalog, upgrade_english_labels, upgrade_pizza_units
from pricing import COUPON, CartLine, Topping, quote


CUSTOMER_FILE = Path(__file__).parent / "data" / "customers.json"


def _create_tables(db: sqlite3.Connection) -> None:
    # The original four-table database already has a menu with local prices.
    db.execute("""
        CREATE TABLE IF NOT EXISTS menu (
            code TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            price_agorot INTEGER NOT NULL CHECK (price_agorot > 0)
        )
    """)
    db.execute("""
        CREATE TABLE customers (
            customer_id TEXT PRIMARY KEY NOT NULL,
            full_name TEXT NOT NULL,
            phone TEXT NOT NULL,
            email TEXT NOT NULL,
            default_address TEXT NOT NULL
        )
    """)
    db.execute("""
        CREATE TABLE cart_items (
            customer_id TEXT NOT NULL REFERENCES customers(customer_id),
            code TEXT NOT NULL REFERENCES menu(code),
            quantity INTEGER NOT NULL CHECK (quantity > 0),
            PRIMARY KEY (customer_id, code)
        )
    """)
    db.execute("""
        CREATE TABLE orders (
            id INTEGER PRIMARY KEY,
            customer_id TEXT NOT NULL REFERENCES customers(customer_id),
            total_agorot INTEGER NOT NULL,
            placed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            delivery_address TEXT
        )
    """)
    db.execute("""
        CREATE TABLE order_items (
            order_id INTEGER NOT NULL REFERENCES orders(id),
            code TEXT NOT NULL,
            quantity INTEGER NOT NULL,
            unit_price_agorot INTEGER NOT NULL,
            discount_agorot INTEGER NOT NULL,
            PRIMARY KEY (order_id, code)
        )
    """)


def _seed_demo_data(db: sqlite3.Connection) -> None:
    """Insert missing demo rows without overwriting saved edits."""
    customers = json.loads(CUSTOMER_FILE.read_text(encoding="utf-8"))
    db.executemany("""
        INSERT INTO customers (customer_id, full_name, phone, email, default_address)
        VALUES (:customer_id, :full_name, :phone, :email, :default_address)
        ON CONFLICT(customer_id) DO NOTHING
    """, customers)
    seed_catalog(db)


def _restore_legacy_orders(db: sqlite3.Connection) -> None:
    """Map the old demo names to IDs. Unknown IDs fail the FK check and roll back."""
    ids = [("C001", "dana"), ("C002", "noa"), ("C003", "maya")]
    db.executemany("UPDATE old_orders SET customer_id = ? WHERE customer_id = ?", ids)
    db.executemany("UPDATE old_cart_items SET customer_id = ? WHERE customer_id = ?", ids)

    # No delivery address was recorded for these orders. Leave it NULL.
    db.execute("""
        INSERT INTO orders (id, customer_id, total_agorot, placed_at)
        SELECT id, customer_id, total_agorot, placed_at FROM old_orders
    """)
    db.execute("""
        INSERT INTO order_items
            (order_id, code, quantity, unit_price_agorot, discount_agorot)
        SELECT order_id, code, quantity, unit_price_agorot, discount_agorot
        FROM old_order_items
    """)
    db.execute("""
        INSERT INTO cart_items (customer_id, code, quantity)
        SELECT customer_id, code, quantity FROM old_cart_items
    """)
    db.execute("DROP TABLE old_order_items")
    db.execute("DROP TABLE old_orders")
    db.execute("DROP TABLE old_cart_items")


def open_database(path: Path | str) -> sqlite3.Connection:
    db = sqlite3.connect(path)
    try:
        db.execute("PRAGMA foreign_keys = ON")
        # Include schema changes, seed data and existing orders in one transaction.
        with db:
            db.execute("BEGIN IMMEDIATE")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version > 5:
                raise RuntimeError("This database requires a newer version of Pizza Manager.")
            legacy = version == 0 and db.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'orders'"
            ).fetchone() is not None
            if legacy:
                # Rebuild the tables so existing databases get the new foreign keys.
                db.execute("ALTER TABLE cart_items RENAME TO old_cart_items")
                db.execute("ALTER TABLE orders RENAME TO old_orders")
                db.execute("ALTER TABLE order_items RENAME TO old_order_items")
            if version == 0:
                _create_tables(db)
            if version < 2:
                upgrade_catalog(db)
            _seed_demo_data(db)
            if legacy:
                _restore_legacy_orders(db)
            if version < 3:
                db.execute("ALTER TABLE orders ADD COLUMN zone TEXT NOT NULL DEFAULT 'legacy'")
                db.execute("ALTER TABLE orders ADD COLUMN delivery_fee INTEGER NOT NULL DEFAULT 0")
                db.execute("ALTER TABLE orders ADD COLUMN combo_discount INTEGER NOT NULL DEFAULT 0")
                db.execute("ALTER TABLE orders ADD COLUMN coupon TEXT")
                db.execute("ALTER TABLE orders ADD COLUMN coupon_discount INTEGER NOT NULL DEFAULT 0")
                db.execute("ALTER TABLE order_items ADD COLUMN name TEXT")
                db.execute("CREATE INDEX customer_orders ON orders(customer_id, id)")
            if version < 5:
                upgrade_pizza_units(db)
                if version in (2, 3):
                    upgrade_english_labels(db)
                db.execute("PRAGMA user_version = 5")
    except Exception:
        db.close()
        raise
    return db


def set_quantity(db: sqlite3.Connection, customer_id: str, code: str, quantity: int) -> None:
    """Set an absolute quantity. Setting it twice has the same effect as once."""
    set_quantities(db, customer_id, [(code, quantity)])


def set_quantities(db: sqlite3.Connection, customer_id: str, changes: list[tuple[str, int]], *, extras=()) -> None:
    """Write all selected lines in one transaction. An invalid line rolls back the entire edit."""
    with db:
        db.execute("BEGIN IMMEDIATE")
        for code, quantity in changes:
            if type(quantity) is not int or quantity < 0:
                raise ValueError("Use a whole number of 0 or more.")
            if not db.execute("SELECT 1 FROM menu WHERE code = ?", (code,)).fetchone():
                raise ValueError("Unknown item. Choose an item from the menu.")
            if quantity == 0:
                db.execute("DELETE FROM cart_items WHERE customer_id = ? AND code = ?",
                           (customer_id, code))
            else:
                db.execute("""
                    INSERT INTO cart_items (customer_id, code, quantity) VALUES (?, ?, ?)
                    ON CONFLICT(customer_id, code) DO UPDATE SET quantity = excluded.quantity
                """, (customer_id, code, quantity))
                db.execute("DELETE FROM cart_toppings WHERE customer_id=? AND code=? AND unit>?",
                           (customer_id, code, quantity))
        for change in extras:
            write_topping(db, customer_id, **change)


def get_cart(db: sqlite3.Connection, customer_id: str) -> list[CartLine]:
    # Only quantities are stored in the cart. Prices always come from the menu.
    rows = db.execute("""
        SELECT m.code, m.name, m.price_agorot, c.quantity
        FROM cart_items AS c JOIN menu AS m ON m.code = c.code
        WHERE c.customer_id = ? ORDER BY m.code
    """, (customer_id,))
    extras: dict[str, list[Topping]] = {}
    for code, topping, name, side, price, unit in db.execute("""
        SELECT c.code, t.code, t.name, c.side, t.price_agorot, c.unit
        FROM cart_toppings c JOIN toppings t ON t.code = c.topping
        WHERE c.customer_id = ? ORDER BY c.code, c.unit, t.code
    """, (customer_id,)):
        extras.setdefault(code, []).append(Topping(topping, name, side, price if side == "full" else price // 2, unit))
    return [CartLine(*row, tuple(extras.get(row[0], ()))) for row in rows]


def checkout(
    db: sqlite3.Connection, customer_id: str, *, delivery_address: str | None = None,
    zone: str = "local", coupon: str | None = None,
) -> tuple[int, int]:
    # Read prices, record the order and empty the cart as one transaction.
    with db:
        db.execute("BEGIN IMMEDIATE")
        lines = get_cart(db, customer_id)
        if not lines:
            raise ValueError("Add an item before checking out.")
        bill = quote(lines, zone, coupon)
        if bill.subtotal < bill.minimum:
            raise ValueError(f"Minimum after discounts for {zone} delivery is ₪{bill.minimum // 100}.")
        if zone == "pickup":
            delivery_address = None
        else:
            if delivery_address is None:
                delivery_address = db.execute(
                    "SELECT default_address FROM customers WHERE customer_id = ?",
                    (customer_id,),
                ).fetchone()[0]
            delivery_address = delivery_address.strip()
            if not delivery_address:
                raise ValueError("Enter a delivery address.")
        order_id = db.execute("""
            INSERT INTO orders (customer_id, total_agorot, delivery_address, zone, delivery_fee,
                                combo_discount, coupon, coupon_discount)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (customer_id, bill.total, delivery_address, zone, bill.delivery_fee, bill.combo,
              COUPON if bill.coupon_discount else None, bill.coupon_discount)).lastrowid
        db.executemany("""
            INSERT INTO order_items
                (order_id, code, quantity, unit_price_agorot, discount_agorot, name)
            VALUES (?, ?, ?, ?, ?, ?)
        """, [(order_id, line.code, line.quantity, line.unit_price, line.discount, line.name)
              for line in lines])
        db.executemany("""
            INSERT INTO order_toppings (order_id, code, topping, name, side, unit_price_agorot, unit)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, [(order_id, line.code, t.code, t.name, t.side, t.price, t.unit)
              for line in lines for t in line.toppings])
        db.execute("DELETE FROM cart_items WHERE customer_id = ?", (customer_id,))
    return order_id, bill.total


def order_history(db: sqlite3.Connection, customer_id: str) -> list[sqlite3.Row]:
    """Newest first. Keep addresses off the summary list."""
    cursor = db.cursor()
    cursor.row_factory = sqlite3.Row
    return cursor.execute("""
        SELECT id, placed_at, zone, total_agorot FROM orders
        WHERE customer_id = ? ORDER BY id DESC
    """, (customer_id,)).fetchall()


def get_receipt(db: sqlite3.Connection, customer_id: str, order_id: int) -> dict:
    """Read only saved values, including discounts and each topping charge."""
    cursor = db.cursor()
    cursor.row_factory = sqlite3.Row
    row = cursor.execute("""
        SELECT id, placed_at, delivery_address, zone, delivery_fee, combo_discount,
               coupon, coupon_discount, total_agorot
        FROM orders WHERE customer_id = ? AND id = ?
    """, (customer_id, order_id)).fetchone()
    if row is None:
        raise ValueError("Order not found.")
    receipt = dict(row)
    items = [dict(item) for item in cursor.execute("""
        SELECT code, COALESCE(name, code) AS name, quantity, unit_price_agorot, discount_agorot
        FROM order_items WHERE order_id = ? ORDER BY code
    """, (order_id,))]
    for item in items:
        item["toppings"] = [dict(t) for t in cursor.execute("""
            SELECT name, side, unit_price_agorot, unit FROM order_toppings
            WHERE order_id = ? AND code = ? ORDER BY unit, topping
        """, (order_id, item["code"]))]
    receipt["items"] = items
    return receipt
