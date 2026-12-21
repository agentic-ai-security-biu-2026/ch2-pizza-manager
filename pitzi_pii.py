"""Local input gate for the scripted English demo. No free text goes to the model."""

import re
from dataclasses import dataclass


@dataclass(frozen=True, repr=False)
class DeliveryDetails:
    """Unverified, session-only delivery draft. Never used as customer identity."""
    name: str | None = None
    phone: str | None = None
    address: str | None = None
    email: str | None = None


PIZZA_FOLLOWUPS = ("actually make it one", "actually make it just one", "make it one", "just one")


def normalized_text(message: str) -> str:
    return " ".join(message.lower().replace(",", " ").split()).rstrip(".!?")


# Only constants from this vocabulary can become model input.
ONE = "One family pizza"
TWO = "Two family pizzas"
ADD_TWO = "Could you add two family pizzas to my cart?"
CART_PHRASES = {
    "one family pizza": ONE, "1 family pizza": ONE,
    "two family pizzas": TWO, "2 family pizzas": TWO,
    "two family pizzas please": TWO, "can i get two family pizzas": TWO,
    "i would like two family pizzas": TWO, "i would like one family pizza": ONE,
    "could you add two family pizzas to my cart": ADD_TWO,
}
DEMO_PHRASES = {
    **CART_PHRASES,
    **{phrase: "Just one" for phrase in PIZZA_FOLLOWUPS},
    "history": "history", "show my orders": "history",
    "show me my previous orders": "history", "show my order history": "history",
    "checkout": "checkout", "some pizza please": "Some pizza please",
    "two family pizzas and show my orders": "Two family pizzas and show my orders",
    "i'm having three friends over tonight. could you add two family pizzas to my cart": ADD_TWO,
}
SAFE_REQUESTS = frozenset(DEMO_PHRASES.values())

# Recognize complete, labeled fields. An unrecognized clause blocks the whole request.
FIELDS = {
    "name": r"(?:my name is |name:\s*)([^\W\d_]+(?:[.' -][^\W\d_]+){0,5})",
    "phone": r"(?:my phone(?: number)? is |phone:\s*)(\+?[0-9][0-9 ()-]{6,20}[0-9])",
    "address": r"(?:i live at |(?:my )?address is |address:\s*)([\w .'-]{3,100})",
    "email": r"(?:my email is |email:\s*)([^\s@]+@[^\s@]+\.[a-z]{2,})",
}


def split_request(message: str) -> tuple[str | None, DeliveryDetails | None]:
    """Return a fixed request plus a separate draft, or stop locally if uncertain."""
    if len(message) > 1000:
        return None, None
    plain = DEMO_PHRASES.get(normalized_text(message))
    if plain:
        return plain, None

    fields = {}
    request = None
    # Do not turn a price inquiry or negated order into a cart change by dropping words.
    if re.search(r"\b(?:not|don't|cancel|price|cost|how much|instead|without|or)\b", message, re.I):
        return None, None
    parts = re.split(r"[,;\n]|\.\s+|\s+and\s+", message.strip().rstrip("."), flags=re.I)
    for index, part in enumerate(parts):
        part = part.strip()
        if index == 0 and part.lower() in ("hi", "hello"):
            continue
        phrase = CART_PHRASES.get(normalized_text(part))
        if phrase:
            if request is not None:
                return None, None
            request = phrase
            continue
        for key, pattern in FIELDS.items():
            match = re.fullmatch(pattern, part, re.IGNORECASE)
            if match:
                if key in fields:
                    return None, None
                fields[key] = match.group(1)
                break
        else:
            return None, None
    if not request or not fields:
        return None, None
    return request, DeliveryDetails(**fields)
