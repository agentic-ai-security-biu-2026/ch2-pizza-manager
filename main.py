"""Run python3 main.py to try the ordering flow, or add --demo for a quick tour."""

import argparse
import sqlite3
from contextlib import closing
from pathlib import Path

from catalog import get_menu, set_topping
from orders import checkout, get_cart, get_receipt, open_database, order_history, set_quantity
from pricing import COUPON, COUPON_MINIMUM, FREE_DELIVERY, ZONES, quote


DATABASE = Path(__file__).with_name("pizzeria.db")
DEMO_CUSTOMER = "C001"


def money(agorot: int) -> str:
    return f"₪{agorot // 100}.{agorot % 100:02d}"


def show_charges(zone, combo, coupon, discount, fee, total):
    if combo:
        print(f"  Personal pizza + can  -{money(combo)}")
    if discount:
        print(f"  {coupon}  -{money(discount)}")
    print(f"  {zone}  {money(fee)}")
    print(f"  Total  {money(total)}")


def show_cart(db: sqlite3.Connection, zone="local", coupon=None) -> None:
    lines = get_cart(db, DEMO_CUSTOMER)
    for line in lines:
        print(f"  {line.quantity} x {line.name} at {money(line.unit_price)}")
        for topping in line.toppings:
            print(f"    + Pizza #{topping.unit}: {topping.name} ({topping.side}) at {money(topping.price)}")
        if line.discount:
            print(f"  Second pizza 50% off   -{money(line.discount)}")
    bill = quote(lines, zone, coupon)
    show_charges(zone, bill.combo, coupon, bill.coupon_discount, bill.delivery_fee, bill.total)
    if coupon and not bill.coupon_discount:
        print(f"  {coupon} pending until {money(COUPON_MINIMUM)} after automatic deals.")
    if bill.subtotal < bill.minimum:
        print(f"  Add {money(bill.minimum - bill.subtotal)} for {zone} delivery.")


def show_receipt(db: sqlite3.Connection, order_id: int) -> None:
    order = get_receipt(db, DEMO_CUSTOMER, order_id)
    print(f"Order #{order_id}  {order['placed_at']} UTC")
    for item in order["items"]:
        qty = item["quantity"]
        print(f"  {qty} x {item['name']} at {money(item['unit_price_agorot'])}")
        for extra in item["toppings"]:
            print(f"    + Pizza #{extra['unit']}: {extra['name']} ({extra['side']}) at {money(extra['unit_price_agorot'])}")
        if item["discount_agorot"]:
            print(f"  Item discount  -{money(item['discount_agorot'])}")
    if order["delivery_address"]:
        print(f"  Deliver to {order['delivery_address']}")
    show_charges(order["zone"], order["combo_discount"], order["coupon"],
                 order["coupon_discount"], order["delivery_fee"], order["total_agorot"])


def show_deals() -> None:
    print("Second family pizza half price once. Extras are separate.")
    print("Save ₪5 per personal pizza paired with cola, zero or orange.")
    print(f"Use 'coupon {COUPON}' for ₪10 off from {money(COUPON_MINIMUM)} after deals.")
    for name, zone in ZONES.items():
        print(f"  {name}  minimum {money(zone.minimum)}  fee {money(zone.fee)}")
    print(f"Free delivery from {money(FREE_DELIVERY)} after deals, before coupon.")



def run_demo(db: sqlite3.Connection) -> None:
    print("Dana orders two family pizzas")
    set_quantity(db, DEMO_CUSTOMER, "pizza", 2)
    show_cart(db)
    print("Dana changes her order to one pizza")
    set_quantity(db, DEMO_CUSTOMER, "pizza", 1)
    show_cart(db)
    order_id, total = checkout(db, DEMO_CUSTOMER)
    print(f"Demo order #{order_id} confirmed for {money(total)}")


def show_menu(db: sqlite3.Connection, code: str | None = None) -> None:
    category = None
    for item in get_menu(db):
        if code is not None and item["code"] != code:
            continue
        if item["category"] != category:
            category = item["category"]
            print(f"\n{category}")
        print(f"  {item['code']:15} {item['name']:22} {money(item['price_agorot']):>8}")
        if code is not None:
            print(f"  {item['portion']} | {item['description'] or 'No description available.'}")
            if item["can_customize"]:
                print("  Type 'toppings' to choose extras.")
            return
    if code is not None:
        raise ValueError("Unknown item. Type 'menu' for item codes.")
    print("Second family pizza at half price, once per order.")


def show_toppings(db: sqlite3.Connection) -> None:
    print("Toppings per pizza | full / half")
    for code, name, price in db.execute("SELECT code, name, price_agorot FROM toppings ORDER BY price_agorot, code"):
        print(f"  {code:12} {name:18} {money(price)} / {money(price // 2)}")
    print("Use 'top pizza olives left'. Choose full, left, right or off.")
    print("Use top pizza olives left 2 for pizza #2. Omit the number to apply to all.")


def order_interactively(db: sqlite3.Connection) -> None:
    print("Pizza Bella | Dana's demo cart")
    show_menu(db)
    print("Set a quantity with 'pizza 2' or 'cola 1'. Use 0 to remove an item.")
    print("Commands: menu, info <code>, toppings, top pizza olives left, cart, checkout, exit")
    print("deals | coupon BELLA10 | coupon off | pickup | delivery local/city/outer [address]")
    print("history | receipt <order number> | Options reset to local after checkout or exit.")
    zone, address, coupon = "local", None, None
    show_cart(db)
    while True:
        try:
            raw = input("> ").strip()
            command = raw.lower().split()
        except (EOFError, KeyboardInterrupt):
            return
        try:
            match command:
                case ["exit"]:
                    return
                case ["checkout"]:
                    order_id, total = checkout(db, DEMO_CUSTOMER, zone=zone, coupon=coupon,
                                               delivery_address=address)
                    print(f"Order #{order_id} saved for {money(total)}")
                    zone, address, coupon = "local", None, None
                case ["history"]:
                    orders = order_history(db, DEMO_CUSTOMER)
                    if not orders:
                        print("No orders yet.")
                    for row in orders:
                        print(f"#{row['id']}  {row['placed_at']} UTC  {row['zone']}  {money(row['total_agorot'])}")
                case ["receipt", number] if number.isdecimal():
                    show_receipt(db, int(number))
                case ["deals"]:
                    show_deals()
                case ["coupon", code]:
                    if code != "off" and code.upper() != COUPON:
                        raise ValueError("Unknown coupon.")
                    coupon = None if code == "off" else COUPON
                    show_cart(db, zone, coupon)
                case ["pickup"]:
                    zone, address = "pickup", None
                    show_cart(db, zone, coupon)
                case ["delivery", target, *parts]:
                    if target not in ZONES or target == "pickup":
                        raise ValueError("Choose delivery local, city or outer.")
                    zone = target
                    address = raw.split(maxsplit=2)[2] if parts else None
                    print(f"Deliver to {address or 'saved profile address'}")
                    show_cart(db, zone, coupon)
                case ["cart"]:
                    show_cart(db, zone, coupon)
                case ["toppings"]:
                    show_toppings(db)
                case ["top", code, topping, side, unit] if unit.isdecimal():
                    set_topping(db, DEMO_CUSTOMER, code, topping, side, unit=int(unit))
                    show_cart(db, zone, coupon)
                case ["top", code, topping, side]:
                    set_topping(db, DEMO_CUSTOMER, code, topping, side)
                    show_cart(db, zone, coupon)
                case ["menu"]:
                    show_menu(db)
                case ["info", code]:
                    show_menu(db, code)
                case [code, quantity] if quantity.isdecimal():
                    set_quantity(db, DEMO_CUSTOMER, code, int(quantity))
                    show_cart(db, zone, coupon)
                case _:
                    print("Try 'menu', 'info bianca', 'pizza 2', 'cart', 'checkout' or 'exit'.")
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
