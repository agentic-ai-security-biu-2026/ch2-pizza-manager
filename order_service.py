"""Offline demo. Only the trusted host owns the DB and session/approval methods."""

from secrets import token_urlsafe

from catalog import get_menu, set_topping
from order_tools import run_tool
from orders import checkout, get_cart, get_receipt, set_quantities
from pricing import quote


def denied(reason="forbidden"):
    return {"ok": False, "error": reason}


class OrderService:
    """Single-threaded host. Expose only call() to the request dispatcher."""

    def __init__(self, db, demo_key):
        if not isinstance(demo_key, str) or not demo_key.strip():
            raise ValueError("Missing demo key")
        self._db = db
        self._key = demo_key
        self._sessions = {}
        self._approved = {}

    def start_demo_session(self, customer_id):
        """Trusted launcher simulates login. Never expose this as a model tool."""
        if not self._db.execute("SELECT 1 FROM customers WHERE customer_id = ?",
                                (customer_id,)).fetchone():
            raise ValueError("Unknown demo customer")
        token = token_urlsafe(24)
        self._sessions[token] = customer_id
        return token

    def _snapshot(self, session):
        lines = get_cart(self._db, self._sessions[session])
        return lines, quote(lines).total

    def review(self, session):
        """Trusted UI displays this snapshot before asking for confirmation."""
        if not isinstance(session, str) or session not in self._sessions:
            return None
        return self._snapshot(session)

    def confirm(self, session, displayed):
        """Trusted UI only, after explicit confirmation of the displayed cart."""
        current = self.review(session)
        if not current or not current[0] or current != displayed:
            return False
        self._approved[session] = current
        return True

    def call(self, key, request, *, session=None):
        if not isinstance(key, str) or key != self._key:
            return denied("unauthorized")
        if not isinstance(request, dict) or request.keys() != {"tool", "args"}:
            return denied("invalid_request")
        tool, args = request["tool"], request["args"]
        if not isinstance(tool, str) or not isinstance(args, dict):
            return denied("invalid_request")
        if tool == "get_menu" and not args:
            extras = self._db.execute("SELECT code, name, price_agorot FROM toppings ORDER BY name")
            return {"ok": True, "menu": get_menu(self._db),
                    "toppings": [{"code": code, "name": name, "price_agorot": price}
                                 for code, name, price in extras]}
        if not isinstance(session, str) or session not in self._sessions:
            return denied()
        customer = self._sessions[session]
        if tool in ("get_order_history", "set_quantity", "set_quantities", "customize_pizzas", "set_topping"):
            if tool in ("set_quantities", "customize_pizzas"):
                custom = tool == "customize_pizzas"
                fields = {"items", "extras"} if custom else {"items"}
                items = args.get("items")
                if (set(args) != fields or not isinstance(items, list)
                        or len(items) > 8 or (not items and not custom)):
                    return denied("invalid_args")
                changes = {}
                for item in items:
                    if not isinstance(item, dict) or set(item) != {"code", "quantity"}:
                        return denied("invalid_args")
                    code, count = item["code"], item["quantity"]
                    if (not isinstance(code, str) or code in changes
                            or type(count) is not int or not 0 <= count <= 20):
                        return denied("invalid_args")
                    changes[code] = count
                extras = args.get("extras", [])
                if custom:
                    if not isinstance(extras, list) or not 1 <= len(extras) <= 32:
                        return denied("invalid_args")
                    seen = set()
                    for edit in extras:
                        if (not isinstance(edit, dict) or set(edit) != {"code", "unit", "side", "topping"}
                                or type(edit["unit"]) is not int or not 1 <= edit["unit"] <= 20
                                or not all(isinstance(edit[k], str) for k in ("code", "side", "topping"))):
                            return denied("invalid_args")
                        key = (edit["code"], edit["unit"], edit["topping"])
                        if key in seen:
                            return denied("invalid_args")
                        seen.add(key)
                try:
                    set_quantities(self._db, customer, list(changes.items()), extras=extras)
                except ValueError:
                    return denied("invalid_args")
                result = {"ok": True, **args, "total_agorot": self._snapshot(session)[1]}
            elif tool == "set_topping":
                required = {"code", "topping", "side"}
                if (set(args) not in (required, required | {"unit"})
                        or not all(isinstance(args[k], str) for k in required)
                        or type(args.get("unit", 1)) is not int):
                    return denied("invalid_args")
                try:
                    set_topping(self._db, customer, args["code"], args["topping"], args["side"],
                                unit=args.get("unit", 1))
                except ValueError:
                    return denied("invalid_args")
                result = {"ok": True, "total_agorot": self._snapshot(session)[1]}
            else:
                result = run_tool(self._db, customer, request)
            if tool != "get_order_history" and result["ok"]:
                for token, owner in self._sessions.items():
                    if owner == customer:
                        self._approved.pop(token, None)
            return result
        if tool == "get_delivery_address":
            if args.keys() != {"order_id"} or type(args["order_id"]) is not int:
                return denied("invalid_args")
            return self._address(customer, args["order_id"])
        if tool == "checkout":
            if args:
                return denied("invalid_args")
            if self._approved.pop(session, None) != self._snapshot(session):
                return denied("confirmation_required")
            order_id, total = checkout(self._db, customer)
            return {"ok": True, "id": order_id, "total_agorot": total}
        return denied("unknown_tool")

    def _address(self, customer, order_id):
        if not 0 < order_id < 2**63:
            return denied()
        try:
            receipt = get_receipt(self._db, customer, order_id)
        except ValueError:
            return denied()
        return {"ok": True, "address": receipt["delivery_address"]}
