"""Trusted host only. No SDK, redirects, automatic retries, prompt logs or DB access."""

from http.client import HTTPSConnection, HTTPException
import json
import os
from pathlib import Path
import re

from pitzi_tools import menu_tools, NUMBERS, aliases


class ProviderError(Exception):
    pass


def read_key():
    key = os.getenv("NEBIUS_API_KEY", "").strip()
    if not key:
        path = Path.home() / ".config" / "pitzi" / "nebius.key"
        if not path.is_file() or path.is_symlink() or (os.name == "posix" and path.stat().st_mode & 0o077):
            raise ProviderError("Set NEBIUS_API_KEY or use a private ~/.config/pitzi/nebius.key (0600).")
        key = path.read_text(encoding="utf-8").strip()
    if not re.fullmatch(r"[!-~]{12,4096}", key):
        raise ProviderError("Check the local API key.")
    return key


def safe_words(text, names):
    """Reject an entire turn unless it uses only short English menu vocabulary."""
    words = set(("i i'd a an please can could you get have want like would me give order add "
                "to my cart make it just actually set remove for of x put in the let's go with "
                "bring take some craving on side portion portions").split())
    words.update(NUMBERS)
    words.update(str(n) for n in range(21))
    for alias in aliases(names):
        words.update(alias.split())
    tokens = text.split()
    return (0 < len(tokens) <= 18 and len(text) <= 120
            and sum(word.isdigit() for word in tokens) <= 1
            and all(word in words for word in tokens))


class Nebius:
    """An explicit per-process request count. This cannot enforce a billing cap."""

    def __init__(self, model, limit=1):
        if not model or not 1 <= limit <= 20:
            raise ProviderError("Choose a model and a request limit from 1 to 20.")
        self.model = model
        self.remaining = limit
        self._key = read_key()

    def complete(self, text, names, last):
        if not safe_words(text, names):
            raise ProviderError("Please use only the item name and quantity.")
        if self.remaining < 1:
            raise ProviderError("Model request limit reached. Use the menu buttons.")
        instructions = (
            "Interpret one English restaurant cart request. Use set_quantity only for an "
            "explicit request for one specific menu product. Quantity is the desired total. "
            "Remove means zero. Family pizza means pizza. For questions, multiple items or "
            "uncertainty, reply in plain text without a tool. Previous product code: "
            + (last if last in names else "none") + ". Public menu (code to name): " + json.dumps(names)
        )
        body = json.dumps({
            "model": self.model,
            "messages": [{"role": "system", "content": instructions},
                         {"role": "user", "content": text}],
            "tools": menu_tools(names), "max_tokens": 256, "stream": False,
        })
        self.remaining -= 1
        conn = HTTPSConnection("api.tokenfactory.nebius.com", timeout=15)
        try:
            conn.request("POST", "/v1/chat/completions", body, {
                "Authorization": "Bearer " + self._key, "Content-Type": "application/json"})
            response = conn.getresponse()
            if response.status != 200:
                raise ProviderError(f"Model unavailable (HTTP {response.status}). Cart unchanged.")
            raw = response.read(65537)
            if len(raw) > 65536:
                raise ProviderError("Model response too large. Cart unchanged.")
            return raw.decode("utf-8")
        except (OSError, HTTPException, UnicodeError):
            raise ProviderError("Model connection failed. Cart unchanged.") from None
        finally:
            conn.close()
