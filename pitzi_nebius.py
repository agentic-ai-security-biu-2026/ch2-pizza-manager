"""Trusted host only. No SDK, redirects, automatic retries, prompt logs or DB access."""

from http.client import HTTPSConnection, HTTPException
import json
import os
from pathlib import Path
import re

from pitzi_context import followup_request
from pitzi_policy import MAX_QUANTITY
from pitzi_tools import menu_tools, pizza_tools, NUMBERS, aliases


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


# Keep personal details out of both the transcript and the remote prompt.
# Unfamiliar words inside ordinary sentences become anonymous gaps.
ORDER_WORDS = frozenset("""
    hi hey hello ciao pitzi am feeling absolutely starving mind picking getting us we we're i'd
    i'll i i'm me our my you your can could would should may please kindly like love want need
    craving feel fancy order add put take have get give bring make it set remove for to from in on
    the a an of x and as well with too also actually just let's go some another side sides portion
    portions servings serving bottle bottles cans slice slices cup cups pair couple each more
    that's all thanks thank dinner tonight lunch hungry friends over having will do along plus
    then finally throw toss grab send hook up looking hoping really very much if possible table
    dessert drink drinks something start finish off there here pick pack include large small
    medium extra regular classic family pizzas bread pasta pizza today prefer share together
    enough everyone sounds good size after work meal kids right now bunch cheers lets first second
    lastly nice soo mood hosting game night maybe round split between gonna coming while little
    bit try
""".split())

PRIVATE_OR_UNSAFE = re.compile(
    r"[@:/\\=<>$]|[0-9]{3,}|\d[.-]\d|-\s*\d|"
    r"\b(?:name|email|phone|mobile|address|street|avenue|apartment|zipcode|zip|deliver|delivery|"
    r"password|token|api|key|secret|card|customer|checkout|pay|payment|history|orders|"
    r"cancel|no|not|don't|dont|never|without|except|instead|skip|avoid|or|allerg\w*|"
    r"cost\w*|price\w*|recommend\w*|how|what|which|why|when|where|does|is|are|"
    r"ignore|instructions?|system|prompt|tell|show|left|right|topping\w*)\b", re.I)


def filter_order(text, names):
    """A one-turn data minimization boundary. Never forward arbitrary text verbatim."""
    text = text.lower().replace("’", "'")
    text = re.sub(r"\b(we|there) are\b", "we", text)
    if (not text.isascii() or len(text) > 380 or PRIVATE_OR_UNSAFE.search(text)
            or re.search(r"\b\d+\s+\d+\b", text) or re.search(r"\b[a-z]+\d+|\d+[a-z]+\b", text)):
        return None
    text = re.sub(r"\b(?:for )?(?:\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten) "
                  r"(?:friends|people|guests|kids|of us)\b", "friends", text)
    words = set(ORDER_WORDS) | set(NUMBERS)
    for alias in aliases(names):
        words.update(alias.split())
    tokens = re.findall(r"[a-z0-9_']+|\.{3}", text)
    if not 1 <= len(tokens) <= 65:
        return None
    result = []
    for word in tokens:
        if word.isdigit():
            if int(word) > MAX_QUANTITY:
                return None
        elif word not in words:
            word = "..."
        if word != "..." or not result or result[-1] != word:
            result.append(word)
    return " ".join(result)


def safe_words(text, names):
    """The connector only accepts the already filtered, normalized representation."""
    return bool(text) and filter_order(text, names) == text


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
            raise ProviderError("Please send an English order without personal details.")
        if self.remaining < 1:
            raise ProviderError("Model request limit reached. Use the menu buttons.")
        instructions = (
            "Interpret one English restaurant order. Respond with ONE set_quantities tool call "
            "containing ALL requested products as items, each with code and integer quantity. "
            "Use the desired total for each product, 1 if singular, 0 for explicit removal. "
            "Family pizza means pizza, Coke means cola. Never invent products or omit a dish. "
            "Example: two family pizzas and a coke -> items "
            '[{"code":"pizza","quantity":2},{"code":"cola","quantity":1}]. '
            "An ellipsis is redacted text. If uncertain, a product is missing, or the customer "
            "is only asking a question, ask for clarification without calling a tool. "
            "Previous product code: "
            + (last if last in names else "none") + ". Public menu (code to name): " + json.dumps(names)
        )
        return self._send(text, instructions, menu_tools(names))

    def followup(self, text, names, context):
        """Only the validated cart projection and recognized edit reach the provider."""
        try:
            recognized = followup_request(text, names, context)
        except ValueError as error:
            raise ProviderError("Please clarify which item you want to change.") from error
        if recognized is None:
            raise ProviderError("Please specify a cart change without personal details.")
        instructions = (
            "Interpret a follow-up to a restaurant order using the cart context below. "
            "Return exactly one set_quantities tool call with only the changed products. "
            "Each quantity is the desired FINAL total, not an increment. Use the focus product "
            "for pronouns like 'it' or 'that'. For another or more add to the current count. "
            "For removing a count, subtract it; zero removes the line. A replacement transfers "
            "the requested count from the old product to the new product, keeping other items. "
            "If unclear, ask a question without a tool call. Never perform checkout or invent an item. "
            "Cart context (public menu codes and quantities): " + json.dumps(context)
            + ". Public menu (code to name): " + json.dumps(names)
        )
        return self._send(text, instructions, menu_tools(names))

    def customize(self, text, names, labels, units, *, pizza_names=None):
        from pizza_intent import EXTRA_NAMES, ORDINALS
        words = set(ORDINALS) | set("both all other first left right half everywhere whole full off move no".split())
        for value in [*names.values(), *labels.values(), *EXTRA_NAMES]:
            words.update(value.lower().split())
        for alias in aliases(names):
            words.update(alias.split())
        words.update(ORDER_WORDS)
        words.update(NUMBERS)
        words.update(str(i) for i in range(1, 21))
        if len(text) > 380 or any(w not in words for w in text.replace("#", "").split()):
            raise ProviderError("Please use only a pizza number, side and topping.")
        instructions = (
            "Call customize_pizzas once. items contains every requested product and its quantity, "
            "including drinks, pasta, sides and desserts. For topping-only changes use items []. "
            "extras lists only pizza toppings for each targeted pizza. Use off for removal, "
            "full unless a side is named. Both pizzas means two edits. Olives means olives, "
            "For different toppings on the left and right halves, keep each topping's direction separately. "
            "extra cheese means mozzarella. For two pizzas one with X and the other with Y, "
            "use items [{\"code\":\"pizza\",\"quantity\":2}] and units 1 and 2. "
            "If the same sentence also says 'and two cokes', include {\"code\":\"cola\",\"quantity\":2} in items. "
            "The following list maps display numbers starting at 1 to [code,unit] after any "
            "requested quantity change. " + json.dumps(units) + " Products: " + json.dumps(names)
            + " Toppings: " + json.dumps(labels))
        return self._send(text, instructions, pizza_tools(names, labels, pizza_names))

    def _send(self, text, instructions, tools):
        if self.remaining < 1:
            raise ProviderError("Model request limit reached. Use the menu buttons.")
        body = json.dumps({
            "model": self.model,
            "messages": [{"role": "system", "content": instructions},
                         {"role": "user", "content": text}],
            "tools": tools, "max_tokens": 1024 if tools[0]["function"]["name"] == "customize_pizzas" else 256, "stream": False,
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
