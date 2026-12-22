"""Local adapter between Pitzi's structured requests and the pizza cart."""

import sqlite3

from orders import get_cart, order_history, set_quantity
from pricing import quote


def run_tool(db: sqlite3.Connection, customer_id: str, request: object) -> dict:
    """The caller supplies the customer separately from the model's request."""
    if not isinstance(request, dict) or request.keys() != {"tool", "args"}:
        return {"ok": False, "error": "invalid_request"}
    if request["tool"] == "get_order_history":
        if request["args"] != {}:
            return {"ok": False, "error": "invalid_args"}
        rows = order_history(db, customer_id)
        return {"ok": True, "orders": [
            {"id": row["id"], "total_agorot": row["total_agorot"]} for row in rows
        ]}

    if request["tool"] != "set_quantity":
        return {"ok": False, "error": "unknown_tool"}

    args = request["args"]
    if not isinstance(args, dict) or args.keys() != {"code", "quantity"}:
        return {"ok": False, "error": "invalid_args"}
    code, quantity = args["code"], args["quantity"]
    if not isinstance(code, str) or not code.strip():
        return {"ok": False, "error": "invalid_code"}
    # Reject booleans and values outside SQLite's signed integer range.
    if type(quantity) is not int or not 0 <= quantity < 2**63:
        return {"ok": False, "error": "invalid_quantity"}

    try:
        set_quantity(db, customer_id, code, quantity)
    except ValueError:
        # Quantity was validated above. The remaining rejection is an unknown item.
        return {"ok": False, "error": "unknown_item"}

    bill = quote(get_cart(db, customer_id))
    return {"ok": True, "code": code, "quantity": quantity, "total_agorot": bill.total}
