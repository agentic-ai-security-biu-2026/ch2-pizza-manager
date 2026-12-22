"""Build the two offline model inputs without access to the chat transcript."""

import re

from pitzi_pii import PIZZA_FOLLOWUPS, SAFE_REQUESTS, normalized_text
from pitzi_policy import MAX_QUANTITY
from pitzi_prompt import SYSTEM_PROMPT
from pitzi_tools import NUMBERS, aliases


def is_pizza_followup(message: str, state: dict) -> bool:
    """The only fact from a prior turn that the mock can receive."""
    return (normalized_text(message) in PIZZA_FOLLOWUPS
            and state.get("last_action") == "set_quantity"
            and state.get("last_product") == "pizza")


def action_messages(message: str) -> list[dict]:
    """Reject free text even if a caller bypasses the chat input gate."""
    if message not in SAFE_REQUESTS:
        raise ValueError("Expected a filtered demo request")
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": message},
    ]


def reply_messages() -> list[dict]:
    """Second round. The approved call and checked result are appended next."""
    return [
        {"role": "system", "content": "Describe the cart result accurately. Do not request tools."},
        {"role": "user", "content": "Summarize this cart update."},
    ]


class FollowupClarification(ValueError):
    """A recognized edit is unclear or cannot be performed on the current cart."""


COUNT = r"(?:[0-9]{1,2}|" + "|".join(NUMBERS) + r"|a|an)"


def menu_context(lines, last):
    """Project the current customer's cart to public product codes and counts."""
    cart = {line.code: line.quantity for line in lines}
    return {"cart": cart, "focus": last if last in cart else None}


def valid_menu_context(context, names):
    if not isinstance(context, dict) or set(context) != {"cart", "focus"}:
        return False
    cart, focus = context["cart"], context["focus"]
    return (isinstance(cart, dict) and isinstance(names, dict)
            and all(code in names and type(count) is int and 1 <= count <= MAX_QUANTITY
                    for code, count in cart.items())
            and (focus is None or (isinstance(focus, str) and focus in cart)))


def count_value(word):
    return int(word) if word.isdigit() else NUMBERS.get(word, 1)


def named_quantity(label, products):
    """Prefer a full menu name, e.g. Four Cheese Gnocchi, over a leading number."""
    label = label.removeprefix("my ").removeprefix("the ")
    if label in products:
        return None, label
    match = re.fullmatch(r"(" + COUNT + r") (.+)", label)
    return (count_value(match[1]), match[2]) if match else (None, label)


def followup_request(text, names, context):
    """Recognize explicit contextual edits and compute the permitted final quantities."""
    if not valid_menu_context(context, names):
        raise ValueError("Invalid menu context")
    if not isinstance(text, str) or len(text) > 380 or not text.isascii():
        return None
    phrase = text.removeprefix("actually ").removeprefix("please ").removesuffix(" please")
    phrase = re.sub(r"^(?:can you |could you |can i (?:get|have) |could i (?:get|have) |"
                    r"i want |i'd like |i would like )", "", phrase)
    cart, focus = context["cart"], context["focus"]
    products = aliases(names)

    def resolve(label):
        label = label.removeprefix("of ").removeprefix("my ").removeprefix("the ")
        code = focus if label in ("", "it", "that", "one", "those", "them") else products.get(label)
        if code not in names:
            raise FollowupClarification("Which menu item would you like to change?")
        return code

    def require_in_cart(code):
        if code not in cart:
            raise FollowupClarification(f"{names[code]} is not in your cart yet.")

    total = re.fullmatch(r"(?:make (?:it|that)(?: just)?|change (?:it|that) to|just) (" + COUNT + r")", phrase)
    named_total = re.fullmatch(r"(?:make|set|change) (.+?) (?:to )?(" + COUNT + r")", phrase)
    more = re.fullmatch(r"(?:add )?(?:another(?: one)?|(" + COUNT + r") more)(?: (.+))?", phrase)
    fewer = re.fullmatch(r"(?:remove|take off) (" + COUNT + r") (.+)", phrase)
    replacement = re.fullmatch(r"(?:replace|swap) (.+?) (?:with|for) (.+)", phrase)
    if total or named_total:
        code = resolve("" if total else named_total[1])
        require_in_cart(code)
        changes = {code: count_value(total[1] if total else named_total[2])}
    elif more:
        code = resolve(more[2] or "")
        increase = count_value(more[1]) if more[1] else 1
        if increase < 1:
            raise FollowupClarification("How many more would you like?")
        changes = {code: cart.get(code, 0) + increase}
    elif fewer:
        code = resolve(fewer[2])
        require_in_cart(code)
        decrease = count_value(fewer[1])
        if not 1 <= decrease <= cart[code]:
            raise FollowupClarification("Please choose how many to remove from your cart.")
        changes = {code: cart[code] - decrease}
    elif replacement:
        source = replacement[1]
        replace_all = source.startswith("all ")
        source_count, source_name = named_quantity(source.removeprefix("all "), products)
        destination_count, destination_name = named_quantity(replacement[2], products)
        old, new = resolve(source_name), resolve(destination_name)
        require_in_cart(old)
        if old == new:
            raise FollowupClarification("Which other menu item would you prefer?")
        if source_count is None:
            if cart[old] > 1 and not replace_all:
                raise FollowupClarification(f"How many of your {names[old]} would you like to replace?")
            source_count = cart[old]
        if (not 1 <= source_count <= cart[old] or (replace_all and source_count != cart[old])
                or (destination_count is not None and destination_count != source_count)):
            raise FollowupClarification("Please specify how many items to exchange.")
        changes = {old: cart[old] - source_count, new: cart.get(new, 0) + source_count}
    else:
        return None

    if any(not 0 <= count <= MAX_QUANTITY for count in changes.values()):
        raise FollowupClarification(f"Please choose a total from 0 to {MAX_QUANTITY} per item.")
    return {"tool": "set_quantities", "args": {"items": [
        {"code": code, "quantity": count} for code, count in changes.items()]}}
