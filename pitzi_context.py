"""Build the two offline model inputs without access to the chat transcript."""

from pitzi_prompt import SYSTEM_PROMPT


PIZZA_FOLLOWUPS = ("actually make it one", "actually make it just one", "make it one", "just one")


def normalized_text(message: str) -> str:
    return " ".join(message.lower().replace(",", " ").split()).rstrip(".!?")


def is_pizza_followup(message: str, state: dict) -> bool:
    """The only fact from a prior turn that the mock can receive."""
    return (normalized_text(message) in PIZZA_FOLLOWUPS
            and state.get("last_action") == "set_quantity"
            and state.get("last_product") == "pizza")


def action_messages(message: str) -> list[dict]:
    """First round. Only the current request needs interpretation."""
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
