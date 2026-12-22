"""Decode one complete, non-streaming chat response without executing anything."""

import json
import re
from dataclasses import dataclass


class MultipleToolCalls(ValueError):
    """Pitzi asks for one action per turn, so no partial execution is allowed."""


@dataclass(frozen=True)
class ToolCall:
    call_id: str
    name: str
    arguments: dict

    def as_request(self) -> dict:
        # Keep the model's call ID separate from the checkout's input.
        return {"tool": self.name, "args": self.arguments}


def safe_question(value):
    """Allow a short, plain clarification question, never an action or personal-data request."""
    if not isinstance(value, str):
        return None
    question = value.strip()
    if (not re.fullmatch(r"[A-Za-z][A-Za-z0-9 ,.'()?-]{0,239}", question)
            or not question.endswith("?")
            or re.search(r"\b(?:password|secret|token|api key|email|phone|address|card|payment|"
                         r"customer id|order history|account|checkout|https?)\b", question, re.I)):
        return None
    return question


def _unique_fields(pairs: list[tuple]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON field")
        result[key] = value
    return result


def _reject_constant(value: str):
    raise ValueError("Invalid JSON number")


def load_object(text: str) -> dict:
    if not isinstance(text, str):
        raise ValueError("Expected JSON text")
    value = json.loads(text, object_pairs_hook=_unique_fields, parse_constant=_reject_constant)
    if not isinstance(value, dict):
        raise ValueError("Expected a JSON object")
    return value


def parse_completion(response: dict | str) -> ToolCall | str:
    """Return assistant text or one proposal. Authorization happens in the chat."""
    # 1. A complete response must contain one finished assistant message.
    if isinstance(response, str):
        response = load_object(response)
    if not isinstance(response, dict):
        raise ValueError("Expected a chat completion")
    choices = response.get("choices")
    if not isinstance(choices, list) or len(choices) != 1 or not isinstance(choices[0], dict):
        raise ValueError("Expected one choice")
    choice = choices[0]
    message = choice.get("message")
    if not isinstance(message, dict) or message.get("role") != "assistant":
        raise ValueError("Expected an assistant message")
    if message.get("refusal") is not None or message.get("function_call") is not None:
        raise ValueError("Unsupported response")

    # 2. Plain content is never interpreted as an instruction to call a tool.
    calls = message.get("tool_calls")
    reason = choice.get("finish_reason")
    content = message.get("content")
    if content is not None and not isinstance(content, str):
        raise ValueError("Invalid assistant content")
    if reason == "stop" and (calls is None or calls == []):
        if not content or not content.strip():
            raise ValueError("Expected text")
        return content

    # 3. Stop before processing any call if more than one was proposed.
    if reason != "tool_calls" or not isinstance(calls, list) or not calls:
        raise ValueError("Incomplete or inconsistent response")
    if len(calls) > 1:
        raise MultipleToolCalls
    call = calls[0]
    if not isinstance(call, dict) or call.get("type") != "function":
        raise ValueError("Expected a function call")

    # 4. The function arguments are a second JSON document inside the response.
    function = call.get("function")
    if not isinstance(function, dict):
        raise ValueError("Missing function")
    call_id = call.get("id")
    name = function.get("name")
    if not isinstance(call_id, str) or not call_id.strip() or not isinstance(name, str) or not name.strip():
        raise ValueError("Missing call ID or function name")
    return ToolCall(call_id, name, load_object(function.get("arguments")))
