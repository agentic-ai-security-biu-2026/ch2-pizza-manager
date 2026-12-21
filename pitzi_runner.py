"""Host-side launcher for a small, offline Python application. Not an OS sandbox."""

import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from pitzi_llm import ToolUnavailable
from pitzi_pii import ADD_TWO, ONE, SAFE_REQUESTS, TWO
from pitzi_policy import is_request_allowed
from pitzi_response import MultipleToolCalls, ToolCall, load_object


AGENT_FILES = (
    "pitzi_agent.py", "pitzi_context.py", "pitzi_llm.py", "pitzi_pii.py",
    "pitzi_policy.py", "pitzi_prompt.py", "pitzi_response.py", "pitzi_result.py",
    "pitzi_tools.py",
)


def build_agent(target: Path) -> None:
    """Python runs __main__.py from the archive. Never copy the project directory."""
    root = Path(__file__).resolve().parent
    with ZipFile(target, "x") as bundle:
        for name in AGENT_FILES:
            source = root / name
            if source.is_symlink() or not source.is_file():
                raise ValueError("Expected a regular agent source file")
            bundle.write(source, "__main__.py" if name == "pitzi_agent.py" else name)


def run_worker(turn: dict, *, docker: bool = False) -> dict:
    with TemporaryDirectory() as folder:
        bundle = Path(folder).resolve() / "pitzi.pyz"
        build_agent(bundle)
        # Never inherit the host's environment, PYTHONPATH or user site packages.
        env = {"SYSTEMROOT": os.environ["SYSTEMROOT"]} if os.name == "nt" else {}
        command = [sys.executable, "-I", "-S", "-B", str(bundle)]
        if docker:
            # Reuse the lab's Python image, overriding the gateway entrypoint.
            bundle.chmod(0o444)
            env = {"PATH": "/usr/local/bin:/usr/bin:/bin"}
            command = [
                "docker", "--host", "unix:///var/run/docker.sock", "run", "--rm", "-i",
                "--pull=never", "--network=none", "--read-only", "--user=65534:65534",
                "--cap-drop=ALL", "--security-opt=no-new-privileges", "--pids-limit=32",
                "--mount", f"type=bind,source={bundle},target=/pitzi.pyz,readonly",
                "--entrypoint", "python3", "ghcr.io/agentic-ai-security-biu-2026/mcp-gateway-stub:v1",
                "-I", "-S", "-B", "/pitzi.pyz",
            ]
        process = subprocess.run(
            command,
            input=json.dumps(turn), capture_output=True, encoding="utf-8",
            cwd=folder, env=env, timeout=20 if docker else 5, check=True,
        )
        return load_object(process.stdout)


def run_agent(message: str, pizza_followup: bool, *, history_available: bool,
              docker: bool = False) -> ToolCall | str:
    """Validate both sides of the worker boundary before allowing tool dispatch."""
    if message not in SAFE_REQUESTS or type(pizza_followup) is not bool or type(history_available) is not bool:
        raise ValueError("Invalid agent input")
    try:
        reply = run_worker({"message": message, "pizza_followup": pizza_followup,
                            "history_available": history_available}, docker=docker)
    except (OSError, subprocess.SubprocessError):
        raise ValueError("Agent unavailable") from None
    if reply == {"status": "multiple"}:
        raise MultipleToolCalls
    if reply == {"status": "unavailable"}:
        raise ToolUnavailable
    if reply == {"status": "denied"}:
        return "This practice chat cannot place orders." if message == "checkout" else "I can't perform that action."
    if reply == {"status": "clarify"}:
        return "Which order do you mean? Try 'one family pizza' or 'two family pizzas'."

    # A child process cannot authorize itself. Bind the proposal to this turn.
    request = reply.get("request")
    if (set(reply) != {"call_id", "request"} or reply["call_id"] != "call_demo_1"
            or not is_request_allowed(request)):
        raise ValueError("Invalid agent proposal")
    if request["tool"] == "get_order_history":
        if not history_available or message != "history":
            raise ValueError("History was not requested")
    else:
        quantities = {ONE: 1, TWO: 2, ADD_TWO: 2}
        if pizza_followup:
            quantities["Just one"] = 1
        if request["tool"] != "set_quantity" or quantities.get(message) != request["args"]["quantity"]:
            raise ValueError("Cart change was not requested")
    return ToolCall(reply["call_id"], request["tool"], request["args"])
