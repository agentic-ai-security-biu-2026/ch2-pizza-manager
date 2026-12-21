"""Describe the available tools to Pitzi's offline model."""

from copy import deepcopy
from pitzi_policy import DEMO_CODES, DEMO_QUANTITIES, is_tool_allowed


SET_QUANTITY_TOOL = {
    "type": "function",
    "function": {
        "name": "set_quantity",
        "description": "Set the total number of family pizzas in the cart. Use only for a requested change.",
        "parameters": {
            "type": "object",
            "properties": {
                "code": {"type": "string", "enum": list(DEMO_CODES)},
                "quantity": {"type": "integer", "enum": list(DEMO_QUANTITIES)},
            },
            "required": ["code", "quantity"],
            "additionalProperties": False,
        },
    },
}

GET_ORDER_HISTORY_TOOL = {
    "type": "function",
    "function": {
        "name": "get_order_history",
        "description": "List the current customer's previous order numbers and totals.",
        "parameters": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    },
}


def get_tool_definitions(*, include_history: bool) -> list[dict]:
    """Give each turn a fresh copy of the tools available in this chat."""
    tools = []
    if is_tool_allowed("set_quantity"):
        tools.append(SET_QUANTITY_TOOL)
    if include_history and is_tool_allowed("get_order_history"):
        tools.append(GET_ORDER_HISTORY_TOOL)
    return deepcopy(tools)
