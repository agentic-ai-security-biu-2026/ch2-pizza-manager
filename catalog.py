"""Shared catalog seeds and SQLite menu upgrade for Pizza Bella."""
import json
import sqlite3
from pathlib import Path

CATALOG = json.loads((Path(__file__).parent / "data" / "menu.json").read_text(encoding="utf-8"))


def upgrade_catalog(db: sqlite3.Connection) -> None:
    # Use individual statements so the caller's transaction also covers the upgrade.
    db.execute("ALTER TABLE menu ADD COLUMN category TEXT NOT NULL DEFAULT 'Other'")
    db.execute("ALTER TABLE menu ADD COLUMN portion TEXT NOT NULL DEFAULT ''")
    db.execute("ALTER TABLE menu ADD COLUMN description TEXT NOT NULL DEFAULT ''")
    db.execute("""ALTER TABLE menu ADD COLUMN can_customize INTEGER NOT NULL DEFAULT 0
                  CHECK (can_customize IN (0, 1))""")
    db.execute("ALTER TABLE menu ADD COLUMN position INTEGER NOT NULL DEFAULT 9999")
    db.execute("""
        CREATE TABLE toppings (
            code TEXT PRIMARY KEY NOT NULL,
            name TEXT NOT NULL,
            price_agorot INTEGER NOT NULL CHECK (price_agorot > 0 AND price_agorot % 2 = 0)
        )
    """)
    db.execute("""
        CREATE TABLE cart_toppings (
            customer_id TEXT NOT NULL,
            code TEXT NOT NULL,
            topping TEXT NOT NULL REFERENCES toppings(code),
            side TEXT NOT NULL CHECK (side IN ('full','left','right')),
            PRIMARY KEY (customer_id, code, topping),
            FOREIGN KEY (customer_id, code) REFERENCES cart_items(customer_id, code)
                ON DELETE CASCADE
        )
    """)
    db.execute("""
        CREATE TABLE order_toppings (
            order_id INTEGER NOT NULL,
            code TEXT NOT NULL,
            topping TEXT NOT NULL,
            name TEXT NOT NULL,
            side TEXT NOT NULL CHECK (side IN ('full','left','right')),
            unit_price_agorot INTEGER NOT NULL CHECK (unit_price_agorot > 0),
            PRIMARY KEY (order_id, code, topping),
            FOREIGN KEY (order_id, code) REFERENCES order_items(order_id, code)
        )
    """)
    for code, original in (("pizza", "Family pizza"), ("garlic", "Garlic bread"), ("cola", "Cola")):
        name = next(item["name"] for item in CATALOG["items"] if item["code"] == code)
        db.execute("UPDATE menu SET name = ? WHERE code = ? AND name = ?", (name, code, original))


def upgrade_english_labels(db: sqlite3.Connection) -> None:
    """Translate only exact demo labels. Keep custom names, amounts and customer data."""
    path = Path(__file__).parent / "data" / "legacy_names.json"
    legacy = json.loads(path.read_text(encoding="utf-8"))
    items = [(row["name"], row["code"], legacy["items"][row["code"]])
             for row in CATALOG["items"] if row["code"] in legacy["items"]]
    extras = [(row["name"], row["code"], legacy["toppings"][row["code"]])
              for row in CATALOG["toppings"] if row["code"] in legacy["toppings"]]
    db.executemany("UPDATE menu SET name = ? WHERE code = ? AND name = ?", items)
    db.executemany("UPDATE toppings SET name = ? WHERE code = ? AND name = ?", extras)
    db.executemany("UPDATE order_items SET name = ? WHERE code = ? AND name = ?", items)
    db.executemany("UPDATE order_toppings SET name = ? WHERE topping = ? AND name = ?", extras)
    db.execute("UPDATE menu SET category = 'Other' WHERE category = ?", (legacy["other"],))


def seed_catalog(db: sqlite3.Connection) -> None:
    # New codes get the shared price. Keep existing local names and prices.
    db.executemany("""
        INSERT INTO menu (code, name, price_agorot, category, portion, description, can_customize, position)
        VALUES (:code, :name, :price_agorot, :category, :portion, :description, :can_customize, :position)
        ON CONFLICT(code) DO UPDATE SET
            category = excluded.category, portion = excluded.portion,
            description = excluded.description, can_customize = excluded.can_customize,
            position = excluded.position
    """, ({**item, "position": i} for i, item in enumerate(CATALOG["items"])))
    db.executemany("""
        INSERT INTO toppings (code, name, price_agorot) VALUES (:code, :name, :price_agorot)
        ON CONFLICT(code) DO NOTHING
    """, CATALOG["toppings"])


def get_menu(db: sqlite3.Connection) -> list[dict]:
    cursor = db.execute("""
        SELECT code, name, price_agorot, category, portion, description, can_customize
        FROM menu ORDER BY position, code
    """)
    keys = [column[0] for column in cursor.description]
    return [dict(zip(keys, row)) for row in cursor]


def set_topping(db: sqlite3.Connection, customer_id: str, code: str, topping: str, side: str) -> None:
    """Set one topping for every pizza on this line. Repeating the command is safe."""
    if side not in ("full", "left", "right", "off"):
        raise ValueError("Choose full, left, right or off.")
    with db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("""
            SELECT 1 FROM cart_items JOIN menu USING (code)
            WHERE customer_id = ? AND code = ? AND can_customize = 1
        """, (customer_id, code)).fetchone():
            raise ValueError("Add a whole pizza to your cart first.")
        if not db.execute("SELECT 1 FROM toppings WHERE code = ?", (topping,)).fetchone():
            raise ValueError("Unknown topping. Type 'toppings' for choices.")
        if side == "off":
            db.execute("DELETE FROM cart_toppings WHERE customer_id = ? AND code = ? AND topping = ?",
                       (customer_id, code, topping))
        else:
            db.execute("""
                INSERT INTO cart_toppings (customer_id, code, topping, side) VALUES (?, ?, ?, ?)
                ON CONFLICT(customer_id, code, topping) DO UPDATE SET side = excluded.side
            """, (customer_id, code, topping, side))
