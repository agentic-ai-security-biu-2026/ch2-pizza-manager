"""Run python3 main.py to try the ordering flow, or add --demo for a quick tour."""

import argparse
import sqlite3
from contextlib import closing
from pathlib import Path

from orders import checkout, get_cart, open_database, set_quantity
from pricing import cart_total


DATABASE = Path(__file__).with_name("pizzeria.db")
DEMO_CUSTOMER = "C001"


def money(agorot: int) -> str:
    return f"₪{agorot // 100}.{agorot % 100:02d}"


def show_cart(db: sqlite3.Connection) -> None:
    lines = get_cart(db, DEMO_CUSTOMER)
    for line in lines:
        print(f"  {line.quantity} x {line.name} at {money(line.unit_price)}")
        if line.discount:
            print(f"  Second pizza 50% off   -{money(line.discount)}")
    print(f"  Total  {money(cart_total(lines))}")


def run_demo(db: sqlite3.Connection) -> None:
    print("Dana orders two family pizzas")
    set_quantity(db, DEMO_CUSTOMER, "pizza", 2)
    show_cart(db)
    print("Dana changes her order to one pizza")
    set_quantity(db, DEMO_CUSTOMER, "pizza", 1)
    show_cart(db)
    order_id, total = checkout(db, DEMO_CUSTOMER)
    print(f"Demo order #{order_id} confirmed for {money(total)}")


def order_interactively(db: sqlite3.Connection) -> None:
    print("Pizza Bella | Dana's demo cart")
    for code, name, price in db.execute("SELECT code, name, price_agorot FROM menu ORDER BY rowid"):
        print(f"  {code:8} {name:15} {money(price)}")
    print("Second family pizza at half price, once per order.")
    print("Set a quantity with 'pizza 2' or 'cola 1'. Use 0 to remove an item.")
    print("Commands: cart, checkout, exit")
    show_cart(db)
    while True:
        try:
            command = input("> ").lower().split()
        except (EOFError, KeyboardInterrupt):
            return
        try:
            match command:
                case ["exit"]:
                    return
                case ["checkout"]:
                    order_id, total = checkout(db, DEMO_CUSTOMER)
                    print(f"Order #{order_id} saved for {money(total)}")
                case ["cart"]:
                    show_cart(db)
                case [code, quantity] if quantity.isdecimal():
                    set_quantity(db, DEMO_CUSTOMER, code, int(quantity))
                    show_cart(db)
                case _:
                    print("Try 'pizza 2', 'cart', 'checkout' or 'exit'.")
        except ValueError as error:
            print(error)
        except OverflowError:
            print("Quantity too large for this order.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Pizza Bella local checkout")
    parser.add_argument("--demo", action="store_true", help="Run the example in a temporary database")
    args = parser.parse_args()
    with closing(open_database(":memory:" if args.demo else DATABASE)) as database:
        if args.demo:
            run_demo(database)
        else:
            order_interactively(database)
