"""Full catalog chat. Keep the basic lesson's tiny tool scope separate."""

import re
import subprocess

from pizza_intent import PizzaStudio, Clarify
from pitzi_context import FollowupClarification, followup_request, menu_context
from pitzi_nebius import ProviderError, clarification_input, filter_order, model_food_input, referenced_food
from pitzi_pii import normalized_text, split_request
from pitzi_policy import MAX_QUANTITY, allowed_menu_change, allowed_recommendation
from pitzi_response import safe_question
from pitzi_runner import run_worker
from pitzi_tools import GNOCCHI_NAME_ALIASES, NUMBERS, aliases, catalog_order, menu_request, order_hints, quantities


MENU_CATEGORIES = {
    "pizza": ("Classic Pizzas", "Specialty Pizzas"),
    "classic pizza": ("Classic Pizzas",),
    "specialty pizza": ("Specialty Pizzas",),
    "pasta": ("Pasta",),
    "salad": ("Salads",),
    "oven item": ("From the Oven",),
    "side or dip": ("Sides and Dips",),
    "drink": ("Drinks",),
    "dessert": ("Desserts",),
}
CATEGORY_ALIASES = {
    **{name: name for name in MENU_CATEGORIES},
    "pizzas": "pizza", "classic pizzas": "classic pizza", "specialty pizzas": "specialty pizza",
    "pastas": "pasta", "salads": "salad", "from the oven": "oven item", "oven items": "oven item",
    "something from the oven": "oven item", "side": "side or dip", "sides": "side or dip",
    "dip": "side or dip", "dips": "side or dip", "sides and dips": "side or dip",
    "drinks": "drink", "beverages": "drink", "beverage": "drink", "desserts": "dessert",
    "something sweet": "dessert",
}


def selection_text(text):
    text = re.sub(r"^(?:(?:hey pitzi|hi pitzi|please) )+", "", text)
    text = re.sub(r"^(?:i want |i would like |i'd like |i'll (?:take|have) |can i (?:get|have) |"
                  r"could i (?:get|have) |show me |show |do you have |"
                  r"(?:what is|what's) (?:in|on) (?:the )?|"
                  r"(?:what|which) (?:kinds? of )?)", "", text)
    return re.sub(r" (?:do you have|are there|on the menu|please)$", "", text)


def edit_key(edit):
    return edit["code"], edit["unit"], edit["topping"]


def money(amount):
    return f"₪{amount // 100}.{amount % 100:02d}"


class MenuChat:
    def __init__(self, session, chat, provider=None):
        self.session = session
        self.chat = chat
        self.provider = provider
        self.last = None
        self.suggestion = None
        catalog = session.catalog()
        self.items = {i["code"]: i for i in catalog["menu"]}
        self.names = {code: item["name"] for code, item in self.items.items()}
        self.toppings = catalog["toppings"]
        self.studio = PizzaStudio(self.items, self.toppings)
        self.snapshot = None
        self.category_choice = None
        self.topping_offer = False
        self.recommendation_active = False
        self.recommendation_category = None

    @property
    def messages(self):
        return self.chat.messages

    def reset(self):
        self.last = self.suggestion = None
        self.studio.pending = None
        self.category_choice = None
        self.topping_offer = False
        self.recommendation_active = False
        self.recommendation_category = None
        self.chat.reset()

    def record(self, question, answer):
        self.messages.extend([{"role": "user", "content": question},
                              {"role": "assistant", "content": answer}])
        return answer

    def change(self, request):
        if not allowed_menu_change(request, self.names):
            return "Invalid selection. Cart unchanged."
        result = self.session.menu_change(request)
        args = request["args"]
        self.topping_offer = False
        self.recommendation_active = False
        self.recommendation_category = None
        if request["tool"] == "customize_pizzas":
            if (result.get("ok") is not True or result.get("items") != args["items"]
                    or result.get("extras") != args["extras"]
                    or type(result.get("total_agorot")) is not int):
                return "Pizza change rejected. Check your cart."
            self.last = None
            return "Pizzas updated. Cart total " + money(result["total_agorot"])
        if request["tool"] == "set_quantities":
            if (result.get("ok") is not True or result.get("items") != args["items"]
                    or type(result.get("total_agorot")) is not int):
                self.last = None
                return "I couldn't update the selection. Check your cart."
            changes = quantities(request)
            selected = [code for code, count in changes.items() if count > 0]
            self.last = selected[0] if len(selected) == 1 else None
            return ("Cart updated. " + self.describe(request) + "\nTotal " + money(result["total_agorot"])
                    + self.offer_toppings(changes))
        if (result.get("ok") is not True or result.get("code") != args["code"]
                or result.get("quantity") != args["quantity"]
                or type(result.get("total_agorot")) is not int):
            self.last = None
            return "I couldn't verify the change. Check your cart."
        self.last = args["code"] if args["quantity"] else None
        name = self.names[args["code"]]
        action = f"{args['quantity']} × {name}" if self.last else f"Removed {name}"
        return f"{action}. Cart total {money(result['total_agorot'])}." + self.offer_toppings(quantities(request))

    def offer_toppings(self, changes):
        if any(code in self.studio.types and qty > 0 for code, qty in changes.items()):
            self.topping_offer = True
            return "\nWould you like any toppings on your pizza?"
        return ""

    def topping_menu(self):
        self.topping_offer = True
        self.category_choice = None
        return ("Here are our toppings (full pizza prices):\n" + "\n".join(
            item["name"] + " · " + money(item["price_agorot"]) for item in self.toppings)
                + "\nWhich toppings would you like? You can choose left, right or full.")

    def model_question(self, text, fallback):
        """Let the provider ask a question when the known restaurant words are safe to send."""
        if not self.provider or not clarification_input(text, self.names, self.studio.labels):
            return fallback
        try:
            context = menu_context(self.session.review()[0], self.last)
            raw = self.provider.clarify(text, self.names, self.studio.labels, context)
            output = run_worker({"products": self.names, "completion": raw}, docker=self.chat.docker_agent)
            return safe_question(output.get("question")) or fallback
        except (ProviderError, TypeError, ValueError, OSError, RecursionError, subprocess.SubprocessError):
            return fallback

    def catalog_preview(self, request, reason=None):
        self.snapshot = self.session.review()
        self.suggestion = request
        prefix = reason + "\n" if reason else ""
        return prefix + "Review your selection:\n" + self.describe(request) + "\nChoose Apply change to update the cart."

    def model_language_proposal(self, text):
        """An unfamiliar food request can reach the model even if local parsing failed."""
        if not self.provider:
            return None
        safe = model_food_input(text, self.names, self.studio.labels)
        if (not safe or "..." in safe or re.search(r"\b(?:what|which|recommend|price|cost|how|no|not|don't|without|or|allerg\w*)\b", safe)
                or not (re.search(r"\b(?:want|like|order|add|get|have|take|bring|give|craving|need|replace|swap)\b", safe)
                        or re.match(r"(?:[0-9]+|one|two|three|four|five|six|seven|eight|nine|ten|a|an) ", safe))):
            return None
        snapshot = self.session.review()
        self.studio.sync(snapshot[0])
        context = menu_context(snapshot[0], self.last)
        fallback = "Could you clarify the dish, quantity or toppings you want? I haven't changed your cart."
        try:
            raw = self.provider.interpret(safe, self.names, self.studio.labels, context, self.studio.units,
                                          pizza_names=self.studio.types)
            output = run_worker({"products": self.names, "completion": raw}, docker=self.chat.docker_agent)
            if set(output) == {"question"} and safe_question(output["question"]):
                return output["question"]
            request = output.get("request")
            if set(output) != {"request"} or not allowed_menu_change(request, self.names):
                return fallback
            products, toppings = referenced_food(safe, self.names, self.studio.labels)
            proposed = quantities(request)
            if not set(proposed).issubset(products):
                return fallback
            if any(count == 0 for count in proposed.values()) and not re.search(r"\b(?:remove|replace|swap)\b", safe):
                return fallback
            counts = [int(word) if word.isdigit() else NUMBERS[word] for word in safe.split()
                      if word.isdigit() or word in NUMBERS]
            if len(proposed) == 1 and len(counts) == 1 and not re.search(r"\b(?:more|another|replace|swap|remove)\b", safe):
                code, quantity = next(iter(proposed.items()))
                count_is_in_name = any(value == counts[0] and name in self.names[code].lower().split()
                                       for name, value in NUMBERS.items())
                if not count_is_in_name and quantity != counts[0]:
                    return fallback
            if request["tool"] == "customize_pizzas":
                args = request["args"]
                units = self.studio.after(args["items"])
                if any(edit["code"] not in self.studio.types or (edit["code"], edit["unit"]) not in units
                       or edit["topping"] not in self.studio.labels or edit["topping"] not in toppings
                       for edit in args["extras"]):
                    return fallback
                return self.review_pizza_proposal(request)
            self.snapshot = snapshot
            self.suggestion = request
            return "Review your selection:\n" + self.describe(request) + "\nChoose Apply change to update the cart."
        except ProviderError as error:
            return str(error)
        except (TypeError, ValueError, OSError, RecursionError, subprocess.SubprocessError):
            return fallback

    def describe(self, request):
        return "\n".join(f"{qty} × {self.names[code]}" if qty else f"Remove {self.names[code]}"
                         for code, qty in quantities(request).items())

    def category_options(self, group):
        return {code: item["name"] for code, item in self.items.items()
                if item["category"] in MENU_CATEGORIES[group]}

    def list_category(self, group, quantity=1):
        options = self.category_options(group)
        if not options:
            return "That category is currently unavailable."
        self.category_choice = (options, quantity)
        return (f"Which {group} would you like?\n" + "\n".join(
            name + " · " + money(self.items[code]["price_agorot"]) for code, name in options.items()))

    def recommendation_reply(self, text):
        category_pattern = r"\b(?:" + "|".join(map(re.escape, sorted(CATEGORY_ALIASES, key=len, reverse=True))) + r")\b"
        mentioned = {CATEGORY_ALIASES[match[0]] for match in re.finditer(category_pattern, text)}
        prior_category = self.recommendation_category
        group = next(iter(mentioned)) if len(mentioned) == 1 else prior_category
        self.recommendation_active = True
        self.recommendation_category = group
        categories = {key: list(self.category_options(key)) for key in MENU_CATEGORIES}
        local_question = "I'd be happy to help! Would you prefer pizza, pasta, salad, a side or dessert?"
        safe = model_food_input(text, self.names, {})
        if self.provider and safe and self.provider.remaining != 0:
            details = {code: {key: item[key] for key in ("name", "category", "description")}
                       for code, item in self.items.items()}
            try:
                raw = self.provider.recommend(safe, details, categories, prior_category)
                output = run_worker({"products": self.names, "categories": categories, "completion": raw},
                                    docker=self.chat.docker_agent)
                if set(output) == {"question"} and safe_question(output["question"]):
                    return output["question"]
                request = output.get("recommendation")
                if set(output) == {"recommendation"} and allowed_recommendation(request, self.names, categories):
                    if request["tool"] == "show_category":
                        chosen = request["args"]["category"]
                        if group is None or chosen == group:
                            self.recommendation_category = chosen
                            return self.list_category(chosen)
                    else:
                        codes = request["args"]["codes"]
                        if group is None or set(codes).issubset(categories[group]):
                            options = {code: self.names[code] for code in codes}
                            self.category_choice = (options, 1)
                            return ("Here are a few options you might enjoy:\n" + "\n".join(
                                name + " · " + money(self.items[code]["price_agorot"]) + " — "
                                + self.items[code]["description"] for code, name in options.items())
                                + "\nWhich one would you like?")
            except (ProviderError, TypeError, ValueError, OSError, RecursionError, subprocess.SubprocessError):
                pass
        return self.list_category(group) if group else local_question

    def category_request(self, text):
        phrase = selection_text(text).removeprefix("the ").removesuffix(" menu")
        quantity = None
        word, _, rest = phrase.partition(" ")
        if word in NUMBERS or word.isdigit() or word in ("a", "an", "some"):
            quantity = NUMBERS.get(word, int(word) if word.isdigit() else 1)
            phrase = rest
        group = CATEGORY_ALIASES.get(phrase)
        # Keep existing explicit orders such as "two pizzas" on the order path.
        if not group or (group == "pizza" and quantity is not None):
            return None
        self.category_choice = None
        self.studio.pending = None
        self.last = None
        if quantity is not None and not 1 <= quantity <= MAX_QUANTITY:
            return "Please choose a quantity from 1 to " + str(MAX_QUANTITY) + "."
        return self.list_category(group, quantity or 1)

    def category_selection(self, text):
        if self.category_choice is None:
            return None
        (options, default_quantity), self.category_choice = self.category_choice, None
        phrase = selection_text(text).removeprefix("the ")
        request = menu_request(phrase, options, None)
        if request is None:
            code = aliases(options).get(phrase)
            if code not in options:
                return None
            request = {"tool": "set_quantity", "args": {"code": code, "quantity": default_quantity}}
        if request["args"]["quantity"] < 1 or not allowed_menu_change(request, options):
            return None
        self.snapshot = self.session.review()
        self.suggestion = request
        return "Review your selection:\n" + self.describe(request) + "\nChoose Apply change to update the cart."

    def pizza_proposal(self, expected):
        if not allowed_menu_change(expected, self.names):
            return "Please check pizza numbers and toppings."
        args = expected["args"]
        units = self.studio.after(args["items"])
        if self.provider:
            raw = self.provider.customize(self.studio.message, self.names, self.studio.labels, units,
                                          pizza_names=self.studio.types)
            output = run_worker({"products": self.names, "completion": raw},
                                docker=self.chat.docker_agent)
            if set(output) == {"question"} and safe_question(output["question"]):
                return output["question"]
            request = output.get("request")
            if (set(output) != {"request"} or not allowed_menu_change(request, self.names)
                    or request["tool"] != "customize_pizzas"
                    or quantities(request) != quantities(expected)
                    or sorted(request["args"]["extras"], key=edit_key) != sorted(args["extras"], key=edit_key)):
                raise ValueError
        return self.review_pizza_proposal(expected)

    def review_pizza_proposal(self, expected):
        args = expected["args"]
        units = self.studio.after(args["items"])
        lines = [self.describe(expected)] if args["items"] else []
        for edit in args["extras"]:
            number = units.index((edit["code"], edit["unit"])) + 1
            name = self.studio.labels[edit["topping"]]
            lines.append(f"Pizza {number} · {name} · {edit['side']}")
        self.snapshot = self.session.review()
        self.suggestion = expected
        return "Review your pizzas:\n" + "\n".join(lines) + "\nChoose Apply change to update the cart."

    def flexible_pizza_proposal(self, text):
        if not self.provider or not clarification_input(text, self.names, self.studio.labels):
            return None
        anchors = self.studio.flexible_anchors(text)
        if anchors is None:
            return None
        expected_items, expected_toppings = anchors
        items = [{"code": code, "quantity": quantity} for code, quantity in expected_items.items()]
        units = self.studio.after(items)
        fallback = "Could you specify which toppings belong on each pizza? Your cart is unchanged."
        try:
            raw = self.provider.customize(text, self.names, self.studio.labels, units,
                                          pizza_names=self.studio.types)
            output = run_worker({"products": self.names, "completion": raw}, docker=self.chat.docker_agent)
            if set(output) == {"question"} and safe_question(output["question"]):
                return output["question"]
            request = output.get("request")
            if (set(output) != {"request"} or not allowed_menu_change(request, self.names)
                    or request["tool"] != "customize_pizzas" or quantities(request) != expected_items):
                return fallback
            extras = request["args"]["extras"]
            requested_sides = {word for word in text.split() if word in ("left", "right")}
            proposed_sides = {edit["side"] for edit in extras if edit["side"] in ("left", "right")}
            if ({edit["topping"] for edit in extras} != expected_toppings or requested_sides != proposed_sides
                    or any(edit["side"] == "off" or edit["code"] not in self.studio.types
                           or (edit["code"], edit["unit"]) not in units
                           or edit["code"] not in expected_items for edit in extras)):
                return fallback
            # The customer's approval is required even when the prediction is plausible.
            return self.review_pizza_proposal(request)
        except ProviderError as error:
            return str(error)
        except (TypeError, ValueError, OSError, RecursionError, subprocess.SubprocessError):
            return fallback

    def followup_proposal(self, text):
        snapshot = self.session.review()
        context = menu_context(snapshot[0], self.last)
        expected = followup_request(text, self.names, context)
        if expected is None:
            return None
        if self.provider:
            completion = self.provider.followup(text, self.names, context)
            turn = {"products": self.names, "completion": completion}
        else:
            turn = {"products": self.names, "text": text, "context": context}
        output = run_worker(turn, docker=self.chat.docker_agent)
        if set(output) == {"question"} and safe_question(output["question"]):
            return output["question"]
        request = output.get("request")
        if (set(output) != {"request"} or not allowed_menu_change(request, self.names)
                or request["tool"] != "set_quantities"
                or quantities(request) != quantities(expected)):
            raise ValueError("Unexpected follow-up proposal")
        # Preserve the existing offline shortcut for exact, already supported quantity commands.
        # Every provider-generated proposal and every new contextual form requires review.
        explicit = menu_request(text, self.names, context["focus"]) if not self.provider else None
        if explicit and quantities(explicit) == quantities(expected):
            return self.change(explicit)
        self.snapshot = snapshot
        self.suggestion = expected
        return "Review your cart change:\n" + self.describe(expected) + "\nChoose Apply change to update the cart."

    def reply(self, message):
        previous, self.suggestion = self.suggestion, None
        text = normalized_text(message)
        if text == "/messages":
            return "\n".join(m["content"] for m in self.messages)
        if text == "/reset":
            self.reset()
            return "New chat"
        if text == "apply change":
            self.category_choice = None
            if previous and self.snapshot != self.session.review():
                return self.record(text, "Your cart changed. Please request a new preview.")
            return self.record(text, self.change(previous) if previous else "No pending change.")
        if re.fullmatch(r"(?:toppings|(?:show|list|give) (?:me )?(?:the |available )?toppings|"
                        r"(?:what|which) (?:pizza )?toppings(?: (?:do you have|can i add|are available|are there))?|"
                        r"what are (?:the |your )?toppings|"
                        r"what can i add to (?:my|the|a) pizza)", text):
            return self.record("Toppings menu", self.topping_menu())
        if self.topping_offer:
            if text in ("yes", "yes please", "sure", "of course"):
                return self.record(text, self.topping_menu())
            self.topping_offer = False
            if text in ("no", "no thanks", "no thank you"):
                return self.record(text, "Of course! Would you like anything else from the menu?")
            if text in self.studio.aliases:
                text = "add " + text
        asks_recommendation = (re.search(r"\b(?:recommend\w*|suggest\w*|what should i (?:eat|order|get)|"
                                         r"what would you (?:eat|choose)|what's good|help me choose)\b", text)
                               or re.fullmatch(r"(?:(?:hey|hi) pitzi )?(?:i am|i'm) (?:really |very |so )?(?:hungry|starving)", text))
        if asks_recommendation:
            self.category_choice = None
            self.last = None
            return self.record("Recommendation request", self.recommendation_reply(text))
        if self.recommendation_active:
            selection = self.category_selection(text)
            if selection:
                self.recommendation_active = False
                self.recommendation_category = None
                return self.record("Menu selection", selection)
            if catalog_order(text, self.names) or re.search(r"\b(?:add|remove|replace|swap|checkout|history|order)\b", text):
                self.recommendation_active = False
                self.recommendation_category = None
            else:
                return self.record("Food preference", self.recommendation_reply(text))
        category = self.category_request(text)
        if category:
            return self.record("Menu category", category)
        selection = self.category_selection(text)
        if selection:
            return self.record("Menu selection", selection)
        try:
            followup = self.followup_proposal(text)
            if followup:
                return self.record(text, followup)
        except FollowupClarification as error:
            return self.record("Cart change", str(error))
        except ProviderError as error:
            return self.record("Cart change", str(error))
        except (ValueError, OSError, RecursionError, subprocess.SubprocessError):
            return self.record("Cart change", "Could not verify the change. Cart unchanged.")
        # The model interprets food orders when available. Exact catalog matches
        # are independent verification and a safe fallback when it is unavailable.
        direct = catalog_order(text, self.names) if self.provider else None
        if direct and allowed_menu_change(direct, self.names) and self.provider.remaining == 0:
            return self.record(text, self.catalog_preview(direct, "The model limit is reached; I found this in the menu."))
        self.studio.sync(self.session.review()[0])
        try:
            custom = self.studio.parse(text)
            if custom:
                return self.record("Pizza request", self.pizza_proposal(custom))
            flexible = self.flexible_pizza_proposal(text)
            if flexible:
                return self.record(text, flexible)
        except Clarify as error:
            question = str(error)
            if not question.startswith("Which pizza"):
                question = (self.flexible_pizza_proposal(text) or self.model_language_proposal(text)
                            or self.model_question(text, question))
            return self.record("Pizza request", question)
        except ProviderError as error:
            return self.record("Pizza request", str(error))
        except (ValueError, OSError, RecursionError, subprocess.SubprocessError):
            return self.record("Pizza request", "Could not verify the pizza changes. Cart unchanged.")
        if text in ("menu", "show menu", "show me the menu"):
            return self.record(text, "\n".join(i["name"] + " · " + money(i["price_agorot"])
                                               for i in self.items.values()))
        if text == "cart":
            lines, total = self.session.review()
            return self.record(text, "\n".join([f"{i.quantity} × {i.name}" for i in lines]
                                               + ["Cart total " + money(total)]))
        if text in ("hi", "hello", "ciao"):
            self.last = None
            return self.record(text, "Ciao! Open the menu or try '2 garlic bread'.")
        simple, details = split_request(message)
        if simple in ("history", "checkout"):
            self.last = None
            return self.chat.reply(simple)
        if details:
            self.chat.delivery_draft = details
            text = normalized_text(simple)
        lookup = re.sub(r"^(?:price|info|how much(?: is| for)?|what is the price of|what's the price of) (?:a |an )?", "", text)
        if lookup != text or (text in aliases(self.names) and text not in GNOCCHI_NAME_ALIASES):
            self.last = None
            item = self.items.get(aliases(self.names).get(lookup))
            if item:
                return self.record(lookup, f"{item['name']} · {money(item['price_agorot'])} "
                                   f"({item['portion']}). {item['description']}.")
            return self.record("[price question]", "Choose a menu item to see its price.")
        filtered = filter_order(text, self.names)
        hints = order_hints(filtered, self.names, self.last) if filtered else {}
        if direct:
            hints = quantities(direct)
        broader = model_food_input(text, self.names, self.studio.labels) if self.provider else None
        if self.provider and not direct and (not hints or (filtered and "..." in filtered and broader != filtered)):
            interpretation = self.model_language_proposal(text)
            if interpretation:
                return self.record("Restaurant request", interpretation)
        if not hints:
            self.last = None
            answer = self.model_question(text, "I'd love to help! Which menu item and quantity would you like?")
            return self.record("[request needs clarification]", answer)
        explicit = menu_request(filtered, self.names, self.last)
        try:
            if self.provider:
                completion = self.provider.complete(filtered, self.names, self.last)
                turn = {"products": self.names, "completion": completion}
            else:
                turn = {"products": self.names, "text": filtered, "last": self.last}
            output = run_worker(turn, docker=self.chat.docker_agent)
            if set(output) == {"question"} and safe_question(output["question"]):
                return self.record(filtered, self.catalog_preview(direct, "The model requested clarification; I found this exact selection in the menu.")
                                   if direct else output["question"])
            request = output.get("request")
            if (set(output) != {"request"} or not allowed_menu_change(request, self.names)
                    or request["tool"] == "customize_pizzas"):
                raise ValueError
            proposed = quantities(request)
            if (proposed.keys() != hints.keys() or any(
                    (count is not None and proposed[code] != count)
                    or (count is None and proposed[code] == 0)
                    for code, count in hints.items())):
                raise ValueError
            if self.provider or not explicit or len(proposed) > 1:
                self.snapshot = self.session.review()
                self.suggestion = request
                answer = ("Review the new quantities:\n" + self.describe(request)
                          + "\nChoose Apply change to update the cart.")
            else:
                answer = self.change(request)
        except ProviderError as error:
            answer = (self.catalog_preview(direct, "The model is unavailable; I found this exact selection in the menu.")
                      if direct else str(error))
        except (OSError, subprocess.SubprocessError, ValueError, RecursionError):
            self.last = None
            answer = (self.catalog_preview(direct, "I couldn't verify the model response; I found this exact selection in the menu.")
                      if direct else "I couldn't verify the whole order. Please clarify the items. Cart unchanged.")
        return self.record(filtered, answer)
