"""One filtered turn in, one proposed action or status out. No cart or credentials."""

import json
import sys

from pitzi_llm import ToolUnavailable, mock_model, propose_action
from pitzi_pii import SAFE_REQUESTS
from pitzi_policy import is_request_allowed
from pitzi_response import MultipleToolCalls, load_object
from pitzi_tools import get_tool_definitions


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


if __name__ == "__main__":
    try:
        result = plan(load_object(sys.stdin.read()))
    except (ValueError, RecursionError):
        result = {"status": "invalid"}
    print(json.dumps(result))
