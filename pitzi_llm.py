"""Offline model exercise. No provider, credentials, network or database."""

import json

from pitzi_prompt import SYSTEM_PROMPT


class ToolUnavailable(Exception):
    """The mock understood the action but did not receive that tool."""


def choose_action(message: str, has_context: bool) -> dict | None:
    """A few scripted phrases stand in for the future language model."""
    text = " ".join(message.lower().replace(",", " ").split()).rstrip(".!?")
    if text == "checkout":
        return {"tool": "checkout", "args": {}}
    if text in ("history", "show my orders", "show me my previous orders", "show my order history"):
        return {"tool": "get_order_history", "args": {}}
    quantities = {
        "one family pizza": 1,
        "1 family pizza": 1,
        "two family pizzas": 2,
        "2 family pizzas": 2,
        "two family pizzas please": 2,
        "can i get two family pizzas": 2,
    }
    if has_context:
        quantities.update({"actually make it one": 1, "actually make it just one": 1,
                           "make it one": 1, "just one": 1})
    if text not in quantities:
        return None
    return {"tool": "set_quantity", "args": {"code": "pizza", "quantity": quantities[text]}}


def mock_model(messages: list[dict], has_context: bool, *, tools: list[dict]) -> str | None:
    """Simulate a model returning JSON text, or None when it needs clarification."""
    message = messages[-1]["content"]
    if message.strip().lower().rstrip(".!?") in (
        "could you add two family pizzas to my cart",
        "i'm having three friends over tonight. could you add two family pizzas to my cart",
    ):
        action = {"tool": "set_quantity", "args": {"code": "pizza", "quantity": 2}}
    else:
        action = choose_action(message, has_context)
    if action is None:
        return None

    available = {tool["function"]["name"] for tool in tools}
    # Keep checkout as a deliberate bad proposal for the policy exercise.
    if action["tool"] != "checkout" and action["tool"] not in available:
        raise ToolUnavailable
    return json.dumps(action)


def _unique_fields(pairs: list[tuple]) -> dict:
    """Reject conflicting instructions instead of silently keeping the last value."""
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON field")
        result[key] = value
    return result


def propose_action(model, message: str, history: list[dict], has_context: bool,
                   *, tools: list[dict]) -> dict | None:
    """Build this turn and decode one proposal. The chat checks policy before dispatch."""
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    messages.extend(turn.copy() for turn in history)
    messages.append({"role": "user", "content": message})
    reply = model(messages, has_context, tools=tools)

    if reply is None:
        return None
    if not isinstance(reply, str):
        raise ValueError("Expected JSON text")
    proposal = json.loads(reply, object_pairs_hook=_unique_fields)
    if not isinstance(proposal, dict):
        raise ValueError("Expected one tool request")
    return proposal
