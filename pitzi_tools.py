"""Describe the available tools to Pitzi's offline model."""

import re
from copy import deepcopy
from pitzi_policy import MAX_LINES, MAX_QUANTITY, DEMO_CODES, DEMO_QUANTITIES, is_tool_allowed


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
    line = deepcopy(SET_QUANTITY_TOOL["function"]["parameters"])
    line["properties"]["code"]["enum"] = list(names)
    line["properties"]["quantity"] = {"type": "integer", "minimum": 0, "maximum": MAX_QUANTITY}
    return [{"type": "function", "function": {
        "name": "set_quantities",
        "description": "Set all requested cart lines together. Zero removes one product.",
        "parameters": {
            "type": "object", "required": ["items"], "additionalProperties": False,
            "properties": {"items": {"type": "array", "items": line,
                                     "minItems": 1, "maxItems": MAX_LINES}},
        },
    }}]


NUMBERS = dict(zip("zero one two three four five six seven eight nine ten".split(), range(11)))

# Common spellings of the public dish. The number is part of its name.
GNOCCHI_NAME_ALIASES = frozenset(("4 cheese gnocchi", "4 cheese nioki", "four cheese nioki",
                                  "four cheese gnoki", "4 cheese gnoki", "nioki", "gnoki"))


def aliases(names, *, catalog_only=False):
    result = ({"pizza": "pizza", "family pizza": "pizza", "family pizzas": "pizza", "pizzas": "pizza"}
              if "pizza" in names else {})
    for code, name in names.items():
        label = name.lower()
        result[label] = code
        if not catalog_only:
            result[code] = code
        if not label.endswith("s"):
            result[label + "s"] = code
    synonyms = {
        "coke": "cola", "cokes": "cola", "coke zero": "zero", "diet coke": "zero",
        "garlic breads": "garlic", "margherita pizzas": "pizza", "margherita pizza": "pizza",
        "personal pizza": "personal", "personal pizzas": "personal", "family margheritas": "pizza",
        "bianca pizza": "bianca", "mushroom bianca pizzas": "bianca",
        "penne with rosa sauce": "rosa", "pasta rosa": "rosa", "regular cola": "cola",
        "tiramisu slices": "tiramisu", "mineral waters": "water",
        "cheese pizza": "pizza", "cheese pizzas": "pizza", "pizzas margherita": "pizza",
        "family size pizzas": "pizza", "family size pizza": "pizza",
        "mushroom bianca pizza": "bianca", "cola zeros": "zero",
        "choco pizza": "sweet", "choco pizzas": "sweet", "chocolate dessert pizza": "sweet",
        "french fries": "fries",
    }
    result.update({word: code for word, code in synonyms.items() if code in names})
    if "gnocchi" in names:
        result.update({name: "gnocchi" for name in GNOCCHI_NAME_ALIASES})
    return result


def menu_request(text, names, last, *, catalog_only=False):
    """Resolve explicit quantities and full product names. Never drop unknown words."""
    products = aliases(names, catalog_only=catalog_only)
    original = text
    text = re.sub(r"^(?:please |(?:can|could) i (?:get|have) |could you |i would like |i'd like |i want |i'll have )", "", text)
    ordered = text != original
    text = re.sub(r"(?: to my cart)?(?: please)?$", "", text)
    followup = re.fullmatch(r"(?:actually )?(?:make it |just |make it just )(\w+)", text)
    if followup and last in names:
        text = followup[1] + " " + last
    if text.startswith("remove "):
        code, quantity = products.get(text[7:]), 0
    else:
        explicit = text.startswith(("add ", "set ", "order "))
        text = re.sub(r"^(?:add|set|order) ", "", text)
        if (explicit or ordered or text in GNOCCHI_NAME_ALIASES) and text in products:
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


def catalog_order(text, names):
    """Recognize complete orders written with public catalog names or known aliases."""
    text = re.sub(r"^(?:(?:hey pitzi|hi pitzi|hello pitzi) )+", "", text)
    text = re.sub(r"^(?:(?:i want|i'd like|i would like) to (?:order|get|have)|"
                  r"(?:can|could|would) you(?: please)? (?:(?:get|bring|give) (?:me|us)|add)) ",
                  "order ", text)
    single = menu_request(text, names, None, catalog_only=True)
    if single:
        return single
    # Match the entire list, including product names containing "and".
    text = re.sub(r"^(?:(?:please|i want|i would like|i'd like|i'll have|can i get|can i have|"
                  r"could i get|could i have|could you add|add|order) )+", "", text).removesuffix(" please")
    products = aliases(names, catalog_only=True)
    if not products:
        return None
    count = r"(?:[0-9]{1,2}|" + "|".join(NUMBERS) + r"|a|an)"
    product_names = "|".join(map(re.escape, sorted(products, key=len, reverse=True)))
    line = re.compile(r"(" + count + r") (" + product_names + r")(?=$| )")
    position, items = 0, {}
    while position < len(text):
        match = line.match(text, position)
        if match is None:
            return None
        word, name = match.groups()
        quantity = int(word) if word.isdigit() else NUMBERS.get(word, 1)
        code = products[name]
        if code in items or not 1 <= quantity <= MAX_QUANTITY or len(items) >= MAX_LINES:
            return None
        items[code] = quantity
        position = match.end()
        if position == len(text):
            break
        separator = re.match(r" (?:and |plus |also )?", text[position:])
        if separator is None:
            return None
        position += len(separator[0])
        if position == len(text):
            return None
    if len(items) < 2:
        return None
    return {"tool": "set_quantities", "args": {"items": [
        {"code": code, "quantity": quantity} for code, quantity in items.items()]}}


def quantities(request):
    """Compare an entire proposal to the customer's request, independent of row order."""
    args = request["args"]
    items = args["items"] if request["tool"] in ("set_quantities", "customize_pizzas") else [args]
    return {row["code"]: row["quantity"] for row in items}


def order_hints(text, names, last):
    """Match the longest dish names first. An unspecified quantity is left to the model."""
    single = menu_request(text, names, last)
    if single:
        return quantities(single)
    products = aliases(names)
    # 'four' is also a code. In 'four pizzas' it is a quantity.
    labels = [name for name in products if name not in NUMBERS]
    pattern = r"\b(?:" + "|".join(map(re.escape, sorted(labels, key=len, reverse=True))) + r")\b"
    found = list(re.finditer(pattern, text))
    if not 1 <= len(found) <= MAX_LINES:
        return {}
    hints = {}
    start = 0
    removing = False
    for match in found:
        code = products[match[0]]
        if code in hints or code not in names:
            return {}
        before = text[start:match.start()].strip()
        if before.endswith("..."):
            # An unknown qualifier directly before a dish may change its identity.
            return {}
        if "..." in before and re.search(r"\.\.\.\s+(?:and|plus|with)\b", before):
            return {}
        # Multiple quantity words without a matching item are ambiguous.
        words = before.split()
        counts = [int(word) if word.isdigit() else NUMBERS[word] for word in words
                  if word.isdigit() or word in NUMBERS]
        if len(counts) > 1 or (counts and counts[0] > MAX_QUANTITY):
            return {}
        if "remove" in words:
            removing = True
        elif set(words).intersection({"add", "get", "put", "include", "order", "give", "take"}):
            removing = False
        if removing:
            if counts:
                return {}
            quantity = 0
        elif counts:
            quantity = counts[0]
        elif "couple" in words or "pair" in words:
            quantity = 2
        elif "a" in words or "an" in words:
            quantity = 1
        elif match[0] in GNOCCHI_NAME_ALIASES:
            quantity = 1
        else:
            quantity = None
        hints[code] = quantity
        start = match.end()
    tail = text[start:].split()
    if "..." in tail and not all(word in {"...", "thanks", "please"} for word in tail):
        return {}
    if any(word.isdigit() or word in NUMBERS or word in ("and", "plus", "with", "remove", "add")
           for word in tail):
        return {}
    return hints


def parse_menu_order(text, names, last):
    """Deterministic local option for common English orders."""
    single = menu_request(text, names, last)
    if single:
        return single
    hints = order_hints(text, names, last)
    if not hints or "..." in text:
        return None
    if len(hints) == 1 and next(iter(hints.values())) is None:
        verbs = {"want", "get", "order", "give", "add", "like", "take", "have",
                 "love", "grab", "craving", "need", "bring"}
        if not verbs.intersection(text.split()):
            return None
    return {"tool": "set_quantities", "args": {"items": [
        {"code": code, "quantity": 1 if count is None else count} for code, count in hints.items()
    ]}}

def pizza_tools(names, toppings, pizza_names=None):
    tool = menu_tools(names)[0]
    function = tool["function"]
    function.update(name="customize_pizzas", description="Propose all requested menu quantities and individual pizza extras together.")
    params = function["parameters"]
    params["required"].append("extras")
    params["properties"]["items"]["minItems"] = 0
    params["properties"]["extras"] = {
        "type": "array", "minItems": 1, "maxItems": 32,
        "items": {"type": "object", "additionalProperties": False,
                  "required": ["code", "unit", "topping", "side"],
                  "properties": {
                      "code": {"type": "string", "enum": list(names if pizza_names is None else pizza_names)},
                      "unit": {"type": "integer", "minimum": 1, "maximum": MAX_QUANTITY},
                      "topping": {"type": "string", "enum": list(toppings)},
                      "side": {"type": "string", "enum": ["full", "left", "right", "off"]}}}}
    return [tool]


def recommendation_tools(names, categories):
    return [
        {"type": "function", "function": {
            "name": "show_category", "description": "Show the real menu items in the category the customer prefers.",
            "parameters": {"type": "object", "additionalProperties": False, "required": ["category"],
                           "properties": {"category": {"type": "string", "enum": list(categories)}}}}},
        {"type": "function", "function": {
            "name": "recommend_items", "description": "Suggest up to three real menu products fitting the preference.",
            "parameters": {"type": "object", "additionalProperties": False, "required": ["codes"],
                           "properties": {"codes": {"type": "array", "minItems": 1, "maxItems": 3,
                                                   "uniqueItems": True, "items": {"type": "string", "enum": list(names)}}}}}}
    ]
