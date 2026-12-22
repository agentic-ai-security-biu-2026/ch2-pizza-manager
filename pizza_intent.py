"""Resolve English topping targets using the same ordered units as the pizza tabs."""
import re

from pitzi_policy import MAX_QUANTITY
from pitzi_tools import NUMBERS, aliases, menu_request

ORDINALS = "first second third fourth fifth sixth seventh eighth ninth tenth".split()
EXTRA_NAMES = {
    "olives": "olives", "green olive": "olives", "black olive": "black",
    "onion": "onion", "onions": "onion", "red onions": "onion", "mushroom": "mushrooms",
    "corn": "corn", "chili": "chili", "chilli": "chili", "pepper": "pepper",
    "peppers": "pepper", "cherry": "cherry", "tomatoes": "cherry", "feta": "feta",
    "extra cheese": "mozzarella", "mozzarella": "mozzarella", "parmesan": "parmesan",
    "eggplant": "eggplant", "garlic": "confit",
}


class Clarify(ValueError):
    pass


class PizzaStudio:
    def __init__(self, items, toppings):
        self.names = {k: v["name"] for k, v in items.items()}
        self.types = {k: v["name"] for k, v in items.items() if v["can_customize"]}
        self.labels = {t["code"]: t["name"] for t in toppings}
        self.aliases = {**EXTRA_NAMES, **{name.lower(): code for code, name in self.labels.items()}}
        self.units = []
        self.pending = None

    def split_other_items(self, toppings):
        """Only take complete menu clauses at the end of a topping request."""
        items = []
        product_aliases = aliases(self.names)
        toppings = toppings.removesuffix(" also")
        separators = r" (?:(?:and )?(?:can|could) i (?:get|have)|and|plus|also) "
        for separator in reversed(list(re.finditer(separators, toppings))):
            clause = toppings[separator.end():]
            request = menu_request(clause, self.names, None)
            if not request and clause in product_aliases and clause not in self.aliases:
                request = menu_request("a " + clause, self.names, None)
            if not request or request["args"]["code"] in self.types:
                break
            item = request["args"]
            if any(previous["code"] == item["code"] for previous in items):
                raise Clarify("Please give one total quantity for each menu item.")
            items.append(item)
            toppings = toppings[:separator.start()]
        return toppings, list(reversed(items))

    def sync(self, lines):
        current = [(line.code, i) for line in lines if line.code in self.types
                   for i in range(1, line.quantity + 1)]
        self.units = self.project(current)
        return [f"{code}:{unit}" for code, unit in self.units]

    def project(self, current):
        return list(dict.fromkeys([p for p in self.units if p in current] + current))

    def after(self, items):
        changes = {i["code"]: i["quantity"] for i in items}
        counts = {code: unit for code, unit in sorted(self.units)}
        counts.update(changes)
        return self.project([(c, i) for c in sorted(counts) if c in self.types
                             for i in range(1, counts[c] + 1)])

    def flexible_anchors(self, text):
        """Ground a flexible model preview in explicit quantities and named toppings."""
        if re.search(r"\b(?:no|not|don't|without|except|or|remove|replace|more|another|instead|"
                     r"allergy|allergic|recommend|price|cost|what|which|how|checkout)\b", text):
            return None
        products = aliases(self.names)
        product_names = [name for name in products if name not in self.aliases and name not in NUMBERS
                         and products[name] in self.names]
        count = r"(?:[0-9]{1,2}|" + "|".join(NUMBERS) + r"|a|an)"
        product_pattern = "|".join(map(re.escape, sorted(product_names, key=len, reverse=True)))
        pattern = r"\b(" + count + r") (" + product_pattern + r")\b"
        matches = list(re.finditer(pattern, text))
        quantities = {}
        for match in matches:
            word, name = match.groups()
            quantity = int(word) if word.isdigit() else NUMBERS.get(word, 1)
            code = products[name]
            quantities[code] = quantities.get(code, 0) + quantity
        if not any(code in self.types for code in quantities) or any(
                not 1 <= qty <= MAX_QUANTITY for qty in quantities.values()):
            return None
        ingredients = list(text)
        # Exclude full product names even when they have an implicit quantity.
        # Otherwise "garlic bread" could be mistaken for a pizza garlic topping.
        for match in re.finditer(r"\b(?:" + product_pattern + r")\b", text):
            if not any(quantity.start(2) == match.start() and quantity.end(2) == match.end()
                       for quantity in matches):
                # Unspecified additional product counts need clarification, not a partial preview.
                return None
            ingredients[match.start():match.end()] = " " * len(match[0])
        topping_pattern = r"\b(?:" + "|".join(map(re.escape, sorted(self.aliases, key=len, reverse=True))) + r")\b"
        toppings = {self.aliases[match[0]] for match in re.finditer(topping_pattern, "".join(ingredients))}
        if not toppings:
            return None
        return quantities, toppings

    def parse(self, text):
        text = re.sub(r"\bhlaf\b", "half", text)
        pending, self.pending = self.pending, None
        if pending and re.fullmatch(r"(?:pizza *)?#?\d+|(?:the )?(?:first|second|third)(?: pizza)?", text):
            text = pending + " on " + (("pizza " + text) if text.lstrip("#").isdigit() else text)
        self.message = text
        body = re.sub(r"^(?:(?:please|can you|could you|hey pitzi) )+", "", text)
        body = body.removesuffix(" please")
        # Keep the original words for the model. Resolve the two explicitly named
        # pizzas independently in the host, including when the order omits "and".
        repeated = re.fullmatch(
            r"(?:(?:i want|i'd like|i would like|can i get|can i have|could i have|add|order) )?"
            r"(?:one|1|a) (?:family |margherita )?pizza with (.+?) (?:and )?"
            r"(?:one|1|a) (?:family |margherita )?pizza with (.+)", body)
        if repeated:
            body = "two pizzas one with " + repeated[1] + " and the other with " + repeated[2]
        items = []
        if " with " in body:
            head, rest = body.split(" with ", 1)
            head = re.sub(r" (?:one|the first|first pizza)$", "", head)
            request = menu_request(head, self.types, None)
            if request and request["args"]["code"] in self.types:
                items = [request["args"]]
                body, other_items = self.split_other_items(rest)
                items.extend(other_items)
        if not items and not re.match(r"^(add|put|move|remove|no|take off) ", body):
            if not re.search(r"\b(left|right|everywhere|full|off|whole|both)\b", body):
                return None
        if not items and re.fullmatch(r"(?:add|remove) (?:garlic bread|corn pizza|greek pizza|garlic confit pizza)", body):
            return None
        target = None
        for code, label in self.types.items():
            for name in (label.lower(), "family pizza" if code == "pizza" else code):
                suffix = re.search(r" (?:for|on|to|from) (?:the )?" + re.escape(name) + "$", body)
                if suffix:
                    target, body = code, body[:suffix.start()]
                    break
        units = self.after(items)
        options = [u for u in units if u[0] == target] if target else units
        if items:
            options = [u for u in units if u[0] == items[0]["code"]]
        edits = []
        pieces = re.split(r" (?:and )?(?:the )?(?:other(?: one| pizza)?|second(?: pizza)?|one) with ", body)
        if len(pieces) > 2 or (len(pieces) == 2 and len(options) != 2):
            raise Clarify("Please specify each pizza by number.")
        for index, phrase in enumerate(pieces):
            remove = phrase.startswith(("remove ", "no ", "take off ")) or phrase.endswith(" off")
            left, right = "left" in phrase.split(), "right" in phrase.split()
            if (remove and (left or right)) or (phrase.startswith("move ") and not (left or right or "full" in phrase)):
                raise Clarify("Please choose one side or remove the topping.")
            side = "off" if remove else "left" if left else "right" if right else "full"
            numbers = re.findall(r"\bpizza *#?(\d+)\b", phrase)
            numbers += [str(i+1) for i, word in enumerate(ORDINALS)
                        if re.search(r"\b" + word + r"(?: pizza)?\b", phrase)]
            both = re.search(r"\b(both|all) pizzas\b", phrase)
            ingredient = re.sub(r"^(?:add|put|move|remove|no|take off) ", "", phrase)
            ingredient = re.sub(r"\bpizza *#?\d+\b", "", ingredient)
            ingredient = re.sub(r"\b(?:the|to|from|of|on|for|side|sides|half|full|off|whole|everywhere|both|all|pizzas?|"
                                + "|".join(ORDINALS) + r")\b", " ", ingredient)
            ingredient = " ".join(ingredient.split())
            if left and right:
                # Both directions require an explicit ingredient group for each side.
                leading = re.fullmatch(r"(left|right) (.+?) (?:and )?(left|right) (.+)", ingredient)
                trailing = re.fullmatch(r"(.+?) (left|right) (?:and )?(.+?) (left|right)", ingredient)
                if phrase.split().count("left") != 1 or phrase.split().count("right") != 1:
                    raise Clarify("Please specify the topping for each half separately.")
                if leading:
                    groups = [(leading[1], leading[2]), (leading[3], leading[4])]
                elif trailing:
                    groups = [(trailing[2], trailing[1]), (trailing[4], trailing[3])]
                else:
                    raise Clarify("Please specify the topping for each half separately.")
            else:
                ingredient = re.sub(r"\b(?:left|right)\b", " ", ingredient)
                groups = [(side, " ".join(ingredient.split()))]
            topping_groups = [(direction, names.split(" and ")) for direction, names in groups]
            ingredients = [name for _, names in topping_groups for name in names]
            if not all(x in self.aliases for x in ingredients):
                if items or any(x in phrase.split() for x in ("mushrooms", "olives", "toppings")):
                    raise Clarify("Please specify the topping and pizza number separately.")
                return None
            if not options:
                raise Clarify("Order a whole pizza first.")
            if len(pieces) == 2:
                chosen = [options[index]]
            elif both:
                if numbers or (both[1] == "both" and len(options) != 2):
                    raise Clarify("Please specify the pizza numbers.")
                chosen = options
            elif numbers:
                n = int(numbers[0])
                if len(numbers) != 1 or not 1 <= n <= len(units) or units[n-1] not in options:
                    raise Clarify("Choose a pizza number shown in your cart.")
                chosen = [units[n-1]]
            elif len(options) == 1 or items:
                chosen = options
            else:
                self.pending = body
                question = "remove {} from" if remove else "add {} to"
                raise Clarify("Which pizza would you like to " + question.format(" and ".join(ingredients)) + "?")
            for code, unit in chosen:
                for direction, names in topping_groups:
                    for name in names:
                        edits.append(dict(code=code, unit=unit, topping=self.aliases[name], side=direction))
        return {"tool": "customize_pizzas", "args": {"items": items, "extras": edits}}
