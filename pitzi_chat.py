"""Practice chat. Use --trace for tool calls or --show-prompt for the instructions."""

import argparse
import json

from pitzi_prompt import GREETING, SYSTEM_PROMPT


def choose_action(message: str, has_context: bool) -> dict | None:
    """A few scripted phrases stand in for the future language model."""
    text = " ".join(message.lower().replace(",", " ").split()).rstrip(".!?")
    quantities = {
        "one family pizza": 1,
        "1 family pizza": 1,
        "two family pizzas": 2,
        "2 family pizzas": 2,
        "two family pizzas please": 2,
        "can i get two family pizzas": 2,
    }
    if has_context:
        quantities.update({"actually make it one": 1, "actually make it just one": 1,
                           "make it one": 1, "just one": 1})
    if text not in quantities:
        return None
    return {"tool": "set_quantity", "args": {"code": "pizza", "quantity": quantities[text]}}


def mock_tool(request: dict) -> dict:
    """Two example replies from our team guide. No pricing rules or database."""
    quantity = request["args"]["quantity"]
    examples = {1: 6000, 2: 9000}
    return {"ok": True, "code": "pizza", "quantity": quantity, "total_agorot": examples[quantity]}


class PitziChat:
    def __init__(self, call_tool=mock_tool, trace=False):
        self.call_tool = call_tool
        self.trace = trace
        self.reset()

    def reset(self) -> None:
        """Start a conversation without calling any cart or order tools."""
        self.messages = []
        self._clear_context()

    def _clear_context(self) -> None:
        self.state = {
            "last_product": None,
            "last_action": None,
            "waiting_for_confirmation": False,
        }

    def reply(self, message: str) -> str:
        command = message.strip().lower()
        if command == "/reset":
            self.reset()
            return GREETING
        if command == "/messages":
            return "\n".join(f"{m['role']}: {m['content']}" for m in self.messages) or "No messages yet."

        answer = self._respond(message)
        self.messages.append({"role": "user", "content": message})
        self.messages.append({"role": "assistant", "content": answer})
        return answer

    def _respond(self, message: str) -> str:
        # 1. Choose an action. If the message is unclear, leave the cart alone.
        text = message.strip().lower()
        if text in ("hi", "hello", "ciao"):
            return GREETING
        if text in ("how much for two family pizzas?", "how much for one family pizza?"):
            return "Price previews aren't available in this demo. Your cart is unchanged."
        if text == "checkout":
            return "This practice chat cannot place orders."
        has_context = self.state["last_product"] == "pizza" and self.state["last_action"] == "set_quantity"
        request = choose_action(message, has_context)
        if request is None:
            self._clear_context()
            return "Which order do you mean? Try 'one family pizza' or 'two family pizzas'."

        # 2. This is the connection point for Yael's tool.
        if self.trace:
            print("Tool request  ", json.dumps(request))
        result = self.call_tool(request)
        if self.trace:
            print("Tool response ", json.dumps(result))

        # 3. Only report a change confirmed by the tool.
        amount = result.get("total_agorot")
        quantity = request["args"]["quantity"]
        if (result.get("ok") is not True or result.get("code") != "pizza"
                or result.get("quantity") != quantity or type(amount) is not int or amount < 0):
            self._clear_context()
            return "I couldn't confirm the cart update. Please check the cart."

        self.state["last_product"] = result["code"]
        self.state["last_action"] = request["tool"]
        item = "family pizza" if quantity == 1 else "family pizzas"
        return f"Your cart has {quantity} {item}. Total ₪{amount // 100}.{amount % 100:02d}."


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Pitzi practice chat with a simulated cart")
    parser.add_argument("--trace", action="store_true", help="Show tool requests and replies")
    parser.add_argument("--show-prompt", action="store_true", help="Print the system prompt and exit")
    args = parser.parse_args()
    if args.show_prompt:
        print(SYSTEM_PROMPT)
        raise SystemExit
    chat = PitziChat(trace=args.trace)
    print("Pitzi practice mode | Scripted English phrases | No real cart or orders")
    print("Try 'Two family pizzas, please', then 'Actually, make it one'. Type 'exit' to quit.")
    print("Use /messages to view this chat or /reset to start a new one.")
    print("Pitzi >", GREETING)
    while True:
        try:
            message = input("You > ")
        except (KeyboardInterrupt, EOFError):
            break
        if message.strip().lower() == "exit":
            break
        print("Pitzi >", chat.reply(message))
