"""Full catalog chat. Keep the basic lesson's tiny tool scope separate."""

import re
import subprocess

from pizza_intent import PizzaStudio, Clarify
from pitzi_nebius import ProviderError, filter_order
from pitzi_pii import normalized_text, split_request
from pitzi_policy import allowed_menu_change
from pitzi_runner import run_worker
from pitzi_tools import aliases, menu_request, order_hints, quantities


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

    @property
    def messages(self):
        return self.chat.messages

    def reset(self):
        self.last = self.suggestion = None
        self.studio.pending = None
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
            self.last = next(iter(changes)) if len(changes) == 1 and all(changes.values()) else None
            return "Cart updated. " + self.describe(request) + "\nTotal " + money(result["total_agorot"])
        if (result.get("ok") is not True or result.get("code") != args["code"]
                or result.get("quantity") != args["quantity"]
                or type(result.get("total_agorot")) is not int):
            self.last = None
            return "I couldn't verify the change. Check your cart."
        self.last = args["code"] if args["quantity"] else None
        name = self.names[args["code"]]
        action = f"{args['quantity']} × {name}" if self.last else f"Removed {name}"
        return f"{action}. Cart total {money(result['total_agorot'])}."

    def describe(self, request):
        return "\n".join(f"{qty} × {self.names[code]}" if qty else f"Remove {self.names[code]}"
                         for code, qty in quantities(request).items())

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
            request = output.get("request")
            if (set(output) != {"request"} or not allowed_menu_change(request, self.names)
                    or request["tool"] != "customize_pizzas"
                    or quantities(request) != quantities(expected)
                    or sorted(request["args"]["extras"], key=edit_key) != sorted(args["extras"], key=edit_key)):
                raise ValueError
        lines = [self.describe(expected)] if args["items"] else []
        for edit in args["extras"]:
            number = units.index((edit["code"], edit["unit"])) + 1
            name = self.studio.labels[edit["topping"]]
            lines.append(f"Pizza {number} · {name} · {edit['side']}")
        self.snapshot = self.session.review()
        self.suggestion = expected
        return "Review your pizzas:\n" + "\n".join(lines) + "\nChoose Apply change to update the cart."

    def reply(self, message):
        previous, self.suggestion = self.suggestion, None
        text = normalized_text(message)
        if text == "/messages":
            return "\n".join(m["content"] for m in self.messages)
        if text == "/reset":
            self.reset()
            return "New chat"
        if text == "apply change":
            if previous and self.snapshot != self.session.review():
                return self.record(text, "Your cart changed. Please request a new preview.")
            return self.record(text, self.change(previous) if previous else "No pending change.")
        self.studio.sync(self.session.review()[0])
        try:
            custom = self.studio.parse(text)
            if custom:
                return self.record("Pizza request", self.pizza_proposal(custom))
        except Clarify as error:
            return self.record("Pizza request", str(error))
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
        if lookup != text or text in aliases(self.names):
            item = self.items.get(aliases(self.names).get(lookup))
            if item:
                return self.record(lookup, f"{item['name']} · {money(item['price_agorot'])} "
                                   f"({item['portion']}). {item['description']}.")
            return self.record("[price question]", "Choose a menu item to see its price.")
        filtered = filter_order(text, self.names)
        hints = order_hints(filtered, self.names, self.last) if filtered else {}
        if not hints:
            self.last = None
            return self.record("[input withheld]", "Please specify the dishes and quantities, "
                               "e.g. 'Two family pizzas and a Coke'. No cart changes.")
        explicit = menu_request(filtered, self.names, self.last)
        try:
            if self.provider:
                completion = self.provider.complete(filtered, self.names, self.last)
                turn = {"products": self.names, "completion": completion}
            else:
                turn = {"products": self.names, "text": filtered, "last": self.last}
            output = run_worker(turn, docker=self.chat.docker_agent)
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
            answer = str(error)
        except (OSError, subprocess.SubprocessError, ValueError, RecursionError):
            self.last = None
            answer = "I couldn't verify the whole order. Please clarify the items. Cart unchanged."
        return self.record(filtered, answer)
