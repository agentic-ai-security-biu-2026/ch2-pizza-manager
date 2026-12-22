"""One filtered turn in, one proposed action or status out. No cart or credentials."""

import json
import sys

from pitzi_context import followup_request
from pitzi_llm import ToolUnavailable, mock_model, propose_action
from pitzi_pii import SAFE_REQUESTS
from pitzi_policy import allowed_menu_change, allowed_recommendation, is_request_allowed
from pitzi_response import MultipleToolCalls, load_object, parse_completion, safe_question
from pitzi_tools import get_tool_definitions, parse_menu_order


def plan(turn: dict) -> dict:
    if set(turn) != {"message", "pizza_followup", "history_available"}:
        return {"status": "invalid"}
    message = turn["message"]
    followup = turn["pizza_followup"]
    history = turn["history_available"]
    if (not isinstance(message, str) or message not in SAFE_REQUESTS
            or type(followup) is not bool or type(history) is not bool):
        return {"status": "invalid"}

    tools = get_tool_definitions(include_history=history)
    try:
        proposal = propose_action(mock_model, message, followup, tools=tools)
    except MultipleToolCalls:
        return {"status": "multiple"}
    except ToolUnavailable:
        return {"status": "unavailable"}
    if isinstance(proposal, str):
        return {"status": "clarify"}
    request = proposal.as_request()
    if not is_request_allowed(request) or proposal.name not in {t["function"]["name"] for t in tools}:
        return {"status": "denied"}
    return {"call_id": proposal.call_id, "request": request}


def plan_menu(turn):
    """Pure planner. The connector and credentials stay outside the archive."""
    names = turn["products"]
    if set(turn) == {"products", "categories", "completion"}:
        proposal = parse_completion(turn["completion"])
        if isinstance(proposal, str):
            question = safe_question(proposal)
            return {"question": question} if question else {"status": "clarify"}
        request = proposal.as_request()
        return {"recommendation": request} if allowed_recommendation(request, names, turn["categories"]) else {"status": "denied"}
    if set(turn) == {"products", "text", "last"}:
        request = parse_menu_order(turn["text"], names, turn["last"])
    elif set(turn) == {"products", "text", "context"}:
        request = followup_request(turn["text"], names, turn["context"])
    elif set(turn) == {"products", "completion"}:
        proposal = parse_completion(turn["completion"])
        if isinstance(proposal, str):
            question = safe_question(proposal)
            return {"question": question} if question else {"status": "clarify"}
        request = proposal.as_request()
    else:
        return {"status": "invalid"}
    if not allowed_menu_change(request, names):
        return {"status": "denied"}
    return {"request": request}


if __name__ == "__main__":
    try:
        turn = load_object(sys.stdin.read())
        result = plan_menu(turn) if "products" in turn else plan(turn)
    except (ValueError, RecursionError):
        result = {"status": "invalid"}
    print(json.dumps(result))
