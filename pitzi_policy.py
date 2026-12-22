"""Agent-side rules for the current practice tools."""

ALLOWED_TOOLS = frozenset({"get_order_history", "set_quantity"})
DEMO_CODES = ("pizza",)
DEMO_QUANTITIES = (1, 2)


def is_tool_allowed(tool_name: object) -> bool:
    """Only explicitly listed tool names can proceed."""
    return isinstance(tool_name, str) and tool_name in ALLOWED_TOOLS


def is_request_allowed(request: object) -> bool:
    """Check the complete request before tracing or calling a tool."""
    if not isinstance(request, dict) or set(request) != {"tool", "args"}:
        return False

    tool = request["tool"]
    args = request["args"]
    if not is_tool_allowed(tool) or not isinstance(args, dict):
        return False

    if tool == "get_order_history":
        # The session supplies the customer identity.
        return args == {}

    if tool == "set_quantity":
        if set(args) != {"code", "quantity"}:
            return False
        # Keep the practice chat limited to one or two family pizzas.
        quantity = args["quantity"]
        return args["code"] in DEMO_CODES and type(quantity) is int and quantity in DEMO_QUANTITIES

    # A newly listed tool also needs explicit argument rules.
    return False


# The full menu is opt-in. The original teaching exercises keep their narrow scope.
MAX_QUANTITY = 20
MAX_LINES = 8


def allowed_menu_change(request, codes) -> bool:
    if not isinstance(request, dict) or set(request) != {"tool", "args"}:
        return False
    if request["tool"] == "customize_pizzas":
        args = request["args"]
        if not is_tool_allowed("set_quantity") or not isinstance(args, dict) or set(args) != {"items", "extras"}:
            return False
        items, extras = args["items"], args["extras"]
        if items != [] and not allowed_menu_change({"tool": "set_quantities", "args": {"items": items}}, codes):
            return False
        if not isinstance(extras, list) or not 1 <= len(extras) <= 32:
            return False
        seen = set()
        for edit in extras:
            if (not isinstance(edit, dict) or set(edit) != {"code", "unit", "topping", "side"}
                    or not isinstance(edit["code"], str) or edit["code"] not in codes
                    or type(edit["unit"]) is not int or not 1 <= edit["unit"] <= MAX_QUANTITY
                    or not isinstance(edit["topping"], str)
                    or edit["side"] not in ("left", "right", "full", "off")):
                return False
            seen.add((edit["code"], edit["unit"], edit["topping"]))
        return len(seen) == len(extras)
    if request["tool"] == "set_quantities":
        args = request["args"]
        if not isinstance(args, dict) or set(args) != {"items"}:
            return False
        items = args["items"]
        if not isinstance(items, list) or not 1 <= len(items) <= MAX_LINES:
            return False
        if not all(allowed_menu_change({"tool": "set_quantity", "args": item}, codes)
                   for item in items):
            return False
        return len({item["code"] for item in items}) == len(items)
    if request["tool"] != "set_quantity" or not is_tool_allowed("set_quantity"):
        return False
    args = request["args"]
    return (isinstance(args, dict) and set(args) == {"code", "quantity"}
            and isinstance(args["code"], str) and args["code"] in codes
            and type(args["quantity"]) is int and 0 <= args["quantity"] <= MAX_QUANTITY)


def allowed_recommendation(request, products, categories):
    """Separate read-only tools: a recommendation cannot change the cart."""
    if not isinstance(request, dict) or set(request) != {"tool", "args"} or not isinstance(request["args"], dict):
        return False
    args = request["args"]
    if request["tool"] == "show_category":
        return set(args) == {"category"} and isinstance(args["category"], str) and args["category"] in categories
    if request["tool"] == "recommend_items":
        codes = args.get("codes")
        return (set(args) == {"codes"} and isinstance(codes, list) and 1 <= len(codes) <= 3
                and all(isinstance(code, str) and code in products for code in codes)
                and len(set(codes)) == len(codes))
    return False
