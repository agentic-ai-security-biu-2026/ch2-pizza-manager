"""SQLite storage for the local Pizza Bella demo."""

import json
import sqlite3
from pathlib import Path

from pricing import CartLine, cart_total


CUSTOMER_FILE = Path(__file__).parent / "data" / "customers.json"
MENU = [
    ("pizza", "Family pizza", 6000),
    ("garlic", "Garlic bread", 1500),
    ("cola", "Cola", 1000),
]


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
    db.executemany("""
        INSERT INTO menu (code, name, price_agorot) VALUES (?, ?, ?)
        ON CONFLICT(code) DO NOTHING
    """, MENU)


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
            if version > 1:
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
            _seed_demo_data(db)
            if legacy:
                _restore_legacy_orders(db)
            if version == 0:
                db.execute("PRAGMA user_version = 1")
    except Exception:
        db.close()
        raise
    return db


def set_quantity(db: sqlite3.Connection, customer_id: str, code: str, quantity: int) -> None:
    """Set an absolute quantity. Setting it twice has the same effect as once."""
    if type(quantity) is not int or quantity < 0:
        raise ValueError("Use a whole number of 0 or more.")
    with db:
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


def get_cart(db: sqlite3.Connection, customer_id: str) -> list[CartLine]:
    # Only quantities are stored in the cart. Prices always come from the menu.
    rows = db.execute("""
        SELECT m.code, m.name, m.price_agorot, c.quantity
        FROM cart_items AS c JOIN menu AS m ON m.code = c.code
        WHERE c.customer_id = ? ORDER BY m.code
    """, (customer_id,))
    return [CartLine(*row) for row in rows]


def checkout(
    db: sqlite3.Connection, customer_id: str, *, delivery_address: str | None = None
) -> tuple[int, int]:
    # Read prices, record the order and empty the cart as one transaction.
    with db:
        db.execute("BEGIN IMMEDIATE")
        lines = get_cart(db, customer_id)
        if not lines:
            raise ValueError("Add an item before checking out.")
        if delivery_address is None:
            delivery_address = db.execute(
                "SELECT default_address FROM customers WHERE customer_id = ?",
                (customer_id,),
            ).fetchone()[0]
        if not delivery_address.strip():
            raise ValueError("Enter a delivery address.")
        total = cart_total(lines)
        order_id = db.execute("""
            INSERT INTO orders (customer_id, total_agorot, delivery_address)
            VALUES (?, ?, ?)
        """, (customer_id, total, delivery_address.strip())).lastrowid
        db.executemany("""
            INSERT INTO order_items
                (order_id, code, quantity, unit_price_agorot, discount_agorot)
            VALUES (?, ?, ?, ?, ?)
        """, [(order_id, line.code, line.quantity, line.unit_price, line.discount)
              for line in lines])
        db.execute("DELETE FROM cart_items WHERE customer_id = ?", (customer_id,))
    return order_id, total
