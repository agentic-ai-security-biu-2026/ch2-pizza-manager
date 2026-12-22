"""Describe the available tools to Pitzi's offline model."""

import re
from copy import deepcopy
from pitzi_policy import MAX_QUANTITY, DEMO_CODES, DEMO_QUANTITIES, is_tool_allowed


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


def menu_tools(names):
    """The provider sees public product names and codes, never customer records."""
    tool = deepcopy(SET_QUANTITY_TOOL)
    function = tool["function"]
    function["description"] = "Set the requested quantity of one product. Zero removes it."
    props = function["parameters"]["properties"]
    props["code"]["enum"] = list(names)
    props["quantity"] = {"type": "integer", "minimum": 0, "maximum": MAX_QUANTITY}
    return [tool]


NUMBERS = dict(zip("zero one two three four five six seven eight nine ten".split(), range(11)))


def aliases(names):
    result = {"family pizza": "pizza", "family pizzas": "pizza", "pizzas": "pizza"}
    for code, name in names.items():
        label = name.lower()
        result[label] = code
        result[code] = code
        if not label.endswith("s"):
            result[label + "s"] = code
    return result


def menu_request(text, names, last):
    """Resolve explicit quantities and full product names. Never drop unknown words."""
    products = aliases(names)
    text = re.sub(r"^(?:please |can i (?:get|have) |could you |i would like |i'd like |i want )", "", text)
    text = re.sub(r"(?: to my cart)?(?: please)?$", "", text)
    followup = re.fullmatch(r"(?:actually )?(?:make it |just |make it just )(\w+)", text)
    if followup and last in names:
        text = followup[1] + " " + last
    if text.startswith("remove "):
        code, quantity = products.get(text[7:]), 0
    else:
        explicit = text.startswith(("add ", "set ", "order "))
        text = re.sub(r"^(?:add|set|order) ", "", text)
        if explicit and text in products:
            code, quantity = products[text], 1
        else:
            word, _, item = text.partition(" ")
            code = products.get(item)
            quantity = int(word) if re.fullmatch("[0-9]{1,2}", word) else NUMBERS.get(word)
            if word in ("a", "an"):
                quantity = 1
    if code not in names or quantity is None or not 0 <= quantity <= MAX_QUANTITY:
        return None
    return {"tool": "set_quantity", "args": {"code": code, "quantity": quantity}}
