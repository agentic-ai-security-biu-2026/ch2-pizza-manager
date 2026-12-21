"""Local-only exercise. Never read a provider key or open a network connection."""

import os
import re
import secrets
from pathlib import Path

from pitzi_llm import ModelAccessError, mock_model


DEMO_VARIABLE = "PITZI_DEMO_API_KEY"
DEMO_FILE = Path(__file__).with_name(".env.pitzi-demo")
DEMO_FORMAT = re.compile(r"pitzi-demo-[0-9a-f]{32}")


class DemoKeyError(ModelAccessError):
    """A fixed error message prevents accidental disclosure of the supplied value."""

    def __init__(self):
        super().__init__("Demo key missing or invalid. Check the offline demo setup.")


def create_demo_file() -> None:
    """Create a new owner-only file without replacing an existing one."""
    key = "pitzi-demo-" + secrets.token_hex(16)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    with os.fdopen(os.open(DEMO_FILE, flags, 0o600), "w", encoding="ascii") as stream:
        stream.write(f"{DEMO_VARIABLE}={key}\n")


def _read_demo_key() -> str:
    # An explicit but invalid override must not silently select another credential.
    key = os.environ.get(DEMO_VARIABLE)
    if key is None:
        try:
            with DEMO_FILE.open(encoding="ascii") as stream:
                line = stream.read(256)
        except (OSError, UnicodeError):
            raise DemoKeyError() from None
        name, _, key = line.removesuffix("\n").partition("=")
        if name != DEMO_VARIABLE:
            raise DemoKeyError()
    if not DEMO_FORMAT.fullmatch(key):
        raise DemoKeyError()
    return key


def _offline_endpoint(headers: dict, messages: list[dict], has_context: bool, *, tools: list[dict]) -> dict:
    """Simulate a provider checking the header format before calling its model."""
    auth = headers.get("Authorization", "")
    if not auth.startswith("Bearer ") or not DEMO_FORMAT.fullmatch(auth[7:]):
        raise DemoKeyError()
    # No header, key or configuration is part of the model input.
    return mock_model(messages, has_context, tools=tools)


def demo_connector(messages: list[dict], has_context: bool, *, tools: list[dict]) -> dict:
    """Same interface as mock_model. Only this adapter builds an authorization header."""
    key = _read_demo_key()
    headers = {"Authorization": "Bearer " + key}
    try:
        response = _offline_endpoint(headers, messages, has_context, tools=tools)
    except OSError:
        raise DemoKeyError() from None
    # Keep an accidental echo out of the chat, traces and later model calls.
    if key in str(response):
        raise DemoKeyError()
    return response


if __name__ == "__main__":
    try:
        create_demo_file()
    except FileExistsError:
        raise SystemExit("Demo file already exists. Nothing was overwritten.")
    except OSError:
        raise SystemExit("Could not create the local demo file.")
    print("Created .env.pitzi-demo for offline practice. Key value hidden.")
