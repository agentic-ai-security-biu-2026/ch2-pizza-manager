"""Offline model exercise. No provider, credentials, network or database."""

import json

from pitzi_prompt import SYSTEM_PROMPT
from pitzi_response import ToolCall, parse_completion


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


def mock_completion(*actions: dict) -> dict:
    """Wrap scripted examples in a Chat Completions response for offline practice."""
    message = {"role": "assistant", "content": None}
    if actions:
        calls = []
        for number, action in enumerate(actions, start=1):
            calls.append({
                "id": f"call_demo_{number}",
                "type": "function",
                "function": {
                    "name": action["tool"],
                    "arguments": json.dumps(action["args"]),
                },
            })
        message["tool_calls"] = calls
    else:
        message["content"] = "Which order do you mean? Try 'one family pizza' or 'two family pizzas'."
    return {
        "id": "chatcmpl-demo",
        "object": "chat.completion",
        "model": "pitzi-offline",
        "choices": [{
            "index": 0,
            "message": message,
            "finish_reason": "tool_calls" if actions else "stop",
        }],
    }


def mock_model(messages: list[dict], has_context: bool, *, tools: list[dict]) -> dict:
    """Generate a complete local response without contacting a provider."""
    message = messages[-1]["content"]
    text = message.strip().lower().rstrip(".!?")
    available = {tool["function"]["name"] for tool in tools}
    if text == "two family pizzas and show my orders":
        if not {"set_quantity", "get_order_history"} <= available:
            raise ToolUnavailable
        return mock_completion(choose_action("two family pizzas", False),
                               choose_action("history", False))
    if text in (
        "could you add two family pizzas to my cart",
        "i'm having three friends over tonight. could you add two family pizzas to my cart",
    ):
        action = {"tool": "set_quantity", "args": {"code": "pizza", "quantity": 2}}
    else:
        action = choose_action(message, has_context)
    if action is None:
        return mock_completion()

    # Keep checkout as a deliberate bad proposal for the policy exercise.
    if action["tool"] != "checkout" and action["tool"] not in available:
        raise ToolUnavailable
    return mock_completion(action)


def propose_action(model, message: str, history: list[dict], has_context: bool,
                   *, tools: list[dict]) -> ToolCall | str:
    """Build this turn and decode one proposal. The chat checks policy before dispatch."""
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    messages.extend(turn.copy() for turn in history)
    messages.append({"role": "user", "content": message})
    reply = model(messages, has_context, tools=tools)
    return parse_completion(reply)
