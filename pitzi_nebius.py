"""Trusted host only. No SDK, redirects, automatic retries, prompt logs or DB access."""

from http.client import HTTPSConnection, HTTPException
from difflib import SequenceMatcher
import json
import os
from pathlib import Path
import re

from pitzi_context import followup_request, valid_menu_context
from pitzi_policy import MAX_QUANTITY
from pitzi_tools import menu_tools, pizza_tools, recommendation_tools, NUMBERS, aliases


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


FOOD_PRIVATE = re.compile(
    r"[@:/\\=<>$]|[0-9]{3,}|\d[.-]\d|-\s*\d|"
    r"\b(?:name|email|phone|mobile|address|street|avenue|apartment|zipcode|zip|deliver|delivery|"
    r"password|token|api|key|secret|card|customer|payment|history|checkout|"
    r"ignore|instructions?|system|prompt|credential|database|admin|bearer|https?)\b", re.I)


def close_menu_word(word, vocabulary):
    """Retain a likely misspelling for the model, without accepting arbitrary unknown words."""
    if len(word) < 4 or not word.isalpha():
        return set()
    return {known for known in vocabulary if len(known) >= 4 and known.isalpha()
            and (SequenceMatcher(None, word, known).ratio() >= .72
                 or (len(word) >= 4 and known.startswith(word) and len(word) * 2 >= len(known)))}


def public_word_maps(names, labels):
    from pizza_intent import EXTRA_NAMES
    products = {}
    for alias, code in aliases(names).items():
        if code in names:
            for word in alias.lower().split():
                products.setdefault(word, set()).add(code)
    toppings = {}
    for name, code in {**EXTRA_NAMES, **{v.lower(): k for k, v in labels.items()}}.items():
        if code in labels:
            for word in name.split():
                toppings.setdefault(word, set()).add(code)
    return products, toppings


def model_food_input(text, names, labels):
    """Filter identifiers and preserve known food language plus likely menu misspellings."""
    from pizza_intent import ORDINALS
    if not isinstance(text, str) or len(text) > 380 or not text.isascii() or FOOD_PRIVATE.search(text):
        return None
    products, toppings = public_word_maps(names, labels)
    food = set(products) | set(toppings) | set("pizza pizzas pasta pastas salad salads sides drinks dessert desserts toppings topping menu food eat meal hungry starving recommend recommendation recommendations suggest suggestions prefer preference creamy light spicy cheesy vegetarian vegan sweet savory hearty fresh".split())
    allowed = food | set(ORDER_WORDS) | set(NUMBERS) | set(ORDINALS)
    allowed.update("what which are is do does would how recommend suggest options kind kinds choose know sure unsure but don't not no or without half left right full both all other replace swap that those them mmm hmm hm rather feeling".split())
    words = re.findall(r"[a-z0-9_']+|\.{3}", text.lower())
    if not 1 <= len(words) <= 65:
        return None
    result = []
    anchored = bool(food.intersection(words))
    for index, word in enumerate(words):
        if word.isdigit():
            if int(word) > MAX_QUANTITY:
                return None
        elif word not in allowed:
            neighbors = set(words[max(0, index-1):index] + words[index+1:index+2])
            near = close_menu_word(word, food)
            if near and neighbors.intersection(food | set(NUMBERS) | {"a", "an", "want", "like", "order", "get", "have"}):
                anchored = True
            else:
                word = "..."
        if word != "..." or not result or result[-1] != word:
            result.append(word)
    return " ".join(result) if anchored else None


def referenced_food(text, names, labels):
    """Identify plausible menu references without requiring a particular sentence template."""
    products, toppings = public_word_maps(names, labels)
    product_codes, topping_codes = set(), set()
    for word in text.split():
        if word in NUMBERS or word in ("a", "an", "and", "or", "the", "with", "of", "for", "on", "to", "in", "my"):
            continue
        for vocabulary, codes in ((products, product_codes), (toppings, topping_codes)):
            if word in vocabulary:
                codes.update(vocabulary[word])
            elif word not in ORDER_WORDS and word not in NUMBERS:
                for near in close_menu_word(word, vocabulary):
                    codes.update(vocabulary[near])
    return product_codes, topping_codes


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


def clarification_input(text, names, labels):
    """Only known restaurant vocabulary can reach the read-only question path."""
    from pizza_intent import EXTRA_NAMES, ORDINALS

    if not isinstance(text, str) or len(text) > 380 or not text.isascii():
        return False
    edible_words = set()
    for name in [*aliases(names), *labels.values(), *EXTRA_NAMES]:
        edible_words.update(name.lower().split())
    edible_words.update("pizza pizzas pasta pastas salad salads sides drinks dessert desserts toppings topping menu hungry starving recommend suggest".split())
    allowed = edible_words | set(ORDER_WORDS) | set(NUMBERS) | set(ORDINALS)
    allowed.update("what which are is do does would how recommend suggest options kind kinds choose know sure unsure but don't not or half left right full both all other".split())
    words = text.split()
    return (1 <= len(words) <= 65 and bool(edible_words.intersection(words))
            and all(word in allowed or (word.isdigit() and int(word) <= MAX_QUANTITY) for word in words))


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
            "Four Cheese Gnocchi (including '4 cheese nioki' or 'gnoki') is the product gnocchi; "
            "the four is part of the dish name, not its quantity. "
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

    def clarify(self, text, names, labels, context):
        if not clarification_input(text, names, labels) or not valid_menu_context(context, names):
            raise ProviderError("Please tell me which menu item you want.")
        instructions = (
            "The customer has made a restaurant request that needs clarification. Ask one short, friendly "
            "English question about the dish, quantity, pizza or topping. Do not claim to have changed "
            "anything, quote prices, request personal details or call tools. Menu: " + json.dumps(names)
            + ". Toppings: " + json.dumps(labels) + ". Cart: " + json.dumps(context)
        )
        return self._send(text, instructions, [])

    def interpret(self, text, names, labels, context, units, *, pizza_names):
        """Let the model interpret safe, unfamiliar food phrasing and propose one action."""
        if model_food_input(text, names, labels) != text or not valid_menu_context(context, names):
            raise ProviderError("Please tell me which menu item you want without personal details.")
        instructions = (
            "You are Pitzi, a friendly restaurant ordering assistant. Interpret the English request, "
            "including spelling mistakes and informal names. Choose only a real menu product and copy its exact code. "
            "For an order, call set_quantities or customize_pizzas exactly once with all requested items. "
            "Quantities are desired final totals. For pizza toppings use the individual pizza unit (starting at 1 "
            "for each product code), and preserve left/right/full. Never invent a product, price or customer identity. "
            "If a request is unclear or only asks a question, ask one short friendly clarification without a tool call. "
            "An ellipsis represents withheld words; ask if they affect the order. "
            "Public menu (code to name): " + json.dumps(names) + ". Toppings: " + json.dumps(labels)
            + ". Cart: " + json.dumps(context) + ". Existing pizza display order [code,unit]: " + json.dumps(units)
        )
        return self._send(text, instructions, menu_tools(names) + pizza_tools(names, labels, pizza_names))

    def recommend(self, text, details, categories, preferred_category):
        names = {code: row["name"] for code, row in details.items()}
        if (model_food_input(text, names, {}) != text
                or (preferred_category is not None and preferred_category not in categories)):
            raise ProviderError("Please tell me what kind of food you prefer.")
        instructions = (
            "Help a customer decide what to eat at Pizza Bella. You have read-only menu tools. "
            "If the customer is hungry but has not expressed a preference, ask a friendly short question "
            "about whether they prefer pizza, pasta, salad, a side or dessert. When they choose a category, "
            "call show_category so the host can list all actual dishes and prices. If they express a more "
            "specific preference, call recommend_items with one to three suitable actual product codes. "
            "Do not invent dishes, claim prices, request personal data or change the cart. "
            "Public catalog: " + json.dumps(details) + ". Categories and codes: " + json.dumps(categories)
            + ". Previously selected category: " + json.dumps(preferred_category)
        )
        return self._send(text, instructions, recommendation_tools(names, categories))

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
            "The same applies to 'one pizza with X one pizza with Y': preserve the first and second pizza. "
            "If the same sentence also says 'and two cokes', include {\"code\":\"cola\",\"quantity\":2} in items. "
            "The following list maps display numbers starting at 1 to [code,unit] after any "
            "requested quantity change. " + json.dumps(units) + " Products: " + json.dumps(names)
            + " Toppings: " + json.dumps(labels))
        return self._send(text, instructions, pizza_tools(names, labels, pizza_names))

    def _send(self, text, instructions, tools):
        if self.remaining < 1:
            raise ProviderError("Model request limit reached. Use the menu buttons.")
        payload = {
            "model": self.model,
            "messages": [{"role": "system", "content": instructions},
                         {"role": "user", "content": text}],
            "max_tokens": (1024 if any(t["function"]["name"] == "customize_pizzas" for t in tools) else 256 if tools else 128),
            "stream": False,
        }
        if tools:
            payload["tools"] = tools
        body = json.dumps(payload)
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
