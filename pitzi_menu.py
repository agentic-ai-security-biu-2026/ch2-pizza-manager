"""Full catalog chat. Keep the basic lesson's tiny tool scope separate."""

import re
import subprocess

from pitzi_nebius import ProviderError, safe_words
from pitzi_pii import normalized_text, split_request
from pitzi_policy import allowed_menu_change
from pitzi_runner import run_worker
from pitzi_tools import aliases, menu_request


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

    @property
    def messages(self):
        return self.chat.messages

    def reset(self):
        self.last = self.suggestion = None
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
        if (result.get("ok") is not True or result.get("code") != args["code"]
                or result.get("quantity") != args["quantity"]
                or type(result.get("total_agorot")) is not int):
            self.last = None
            return "I couldn't verify the change. Check your cart."
        self.last = args["code"] if args["quantity"] else None
        name = self.names[args["code"]]
        action = f"{args['quantity']} × {name}" if self.last else f"Removed {name}"
        return f"{action}. Cart total {money(result['total_agorot'])}."

    def reply(self, message):
        previous, self.suggestion = self.suggestion, None
        text = normalized_text(message)
        if text == "/messages":
            return "\n".join(m["content"] for m in self.messages)
        if text == "/reset":
            self.reset()
            return "New chat"
        if text == "apply change":
            return self.record(text, self.change(previous) if previous else "No pending change.")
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
        expected = menu_request(text, self.names, self.last)
        verbs = {"get", "have", "want", "like", "give", "order", "add", "put", "bring", "take", "remove"}
        flexible = self.provider and verbs.intersection(text.split())
        if not safe_words(text, self.names) or not (expected or flexible):
            self.last = None
            return self.record("[input withheld]", "Try one item at a time, e.g. '2 Penne Rosa', or open the menu.")
        try:
            if self.provider:
                completion = self.provider.complete(text, self.names, self.last)
                turn = {"products": self.names, "completion": completion}
            else:
                turn = {"products": self.names, "text": text, "last": self.last}
            output = run_worker(turn, docker=self.chat.docker_agent)
            request = output.get("request")
            if (set(output) != {"request"} or not allowed_menu_change(request, self.names)
                    or (expected and request != expected)):
                raise ValueError
            if self.provider:
                # Every external suggestion requires separate, visible customer consent.
                self.suggestion = request
                args = request["args"]
                change = f"Set {self.names[args['code']]} to {args['quantity']}?"
                answer = change + " Choose Apply change to update the cart."
            else:
                answer = self.change(request)
        except ProviderError as error:
            answer = str(error)
        except (OSError, subprocess.SubprocessError, ValueError, RecursionError):
            answer = "I couldn't verify a single menu change. Cart unchanged."
        return self.record(text, answer)
