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
