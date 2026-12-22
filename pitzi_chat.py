"""Local host for the practice chat. Owns session, private input and tool execution."""

import argparse
import json

from pitzi_context import is_pizza_followup
from pitzi_demo import DEMO_CUSTOMERS, DemoSession, demo_database, mock_tool
from pitzi_llm import ModelAccessError, ToolUnavailable, choose_action, finish_cart_reply, mock_model, propose_action
from pitzi_pii import DeliveryDetails, split_request
from pitzi_policy import is_request_allowed
from pitzi_prompt import GREETING, SYSTEM_PROMPT
from pitzi_response import MultipleToolCalls
from pitzi_result import cart_replies, checked_cart_result
from pitzi_runner import run_agent
from pitzi_tools import get_tool_definitions


def format_history(result: dict) -> str:
    unavailable = "I couldn't retrieve your order history."
    orders = result.get("orders")
    if result.get("ok") is not True or not isinstance(orders, list):
        return unavailable
    if not orders:
        return "You have no previous orders."
    lines = []
    for order in orders:
        if not isinstance(order, dict) or type(order.get("id")) is not int:
            return unavailable
        amount = order.get("total_agorot")
        if type(amount) is not int or amount < 0:
            return unavailable
        lines.append(f"Order #{order['id']} — ₪{amount // 100}.{amount % 100:02d}")
    return "\n".join(lines)


class PitziChat:
    def __init__(self, call_tool=mock_tool, trace=False, *, model=None, history_available=False,
                 separate_agent=False, docker_agent=False):
        separate_agent = separate_agent or docker_agent
        self.docker_agent = docker_agent
        if separate_agent and model is not None:
            raise ValueError("Separate agent mode uses the offline model only")
        self.call_tool = call_tool
        self.trace = trace
        self.separate_agent = separate_agent
        self.model = mock_model if separate_agent else model
        self.history_available = history_available
        self.reset()

    def reset(self) -> None:
        """Start a conversation without calling any cart or order tools."""
        self.messages = []
        self.delivery_draft: DeliveryDetails | None = None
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

        # Keep the original input on this side of the privacy boundary.
        if command in ("hi", "hello", "ciao"):
            self._clear_context()
            visible, answer = command, GREETING
        elif command.startswith(("how much ", "what is the price of ", "what's the price of ")):
            self._clear_context()
            visible = "[price question]"
            answer = "Price previews aren't available in this demo. Your cart is unchanged."
        else:
            request, details = split_request(message)
            if request is None:
                self._clear_context()
                visible = "[unrecognized input withheld]"
                answer = "Which order do you mean? Please send just the item and quantity."
                if self.trace:
                    print("Privacy        Input withheld. No model or tool called.")
            else:
                if details is not None:
                    self.delivery_draft = details
                visible = request
                if self.trace:
                    print("Privacy        Filtered request:", request)
                answer = self._respond(request)
        self.messages.append({"role": "user", "content": visible})
        self.messages.append({"role": "assistant", "content": answer})
        return answer

    def _respond(self, message: str) -> str:
        # 1. Choose an action. If the message is unclear, leave the cart alone.
        pizza_followup = is_pizza_followup(message, self.state)
        offered = None
        if self.model is None:
            request = choose_action(message, pizza_followup)
        else:
            tools = get_tool_definitions(include_history=self.history_available)
            offered = [tool["function"]["name"] for tool in tools]
            if self.trace:
                print("Model context  Current request only | pizza follow-up:", pizza_followup)
                print("Model tools  ", ", ".join(offered) or "(none)")
            try:
                if self.separate_agent:
                    if self.trace:
                        print("Agent process  Filtered request and two flags only")
                    proposal = run_agent(message, pizza_followup, history_available=self.history_available,
                                         docker=self.docker_agent)
                else:
                    proposal = propose_action(self.model, message, pizza_followup, tools=tools)
            except ModelAccessError:
                self._clear_context()
                return "Demo key missing or invalid. No tool was called."
            except MultipleToolCalls:
                self._clear_context()
                return "Please ask for one action at a time. No tool was called."
            except ToolUnavailable:
                self._clear_context()
                return "That tool isn't available in this chat. No tool was called."
            except (ValueError, RecursionError):
                self._clear_context()
                if self.separate_agent:
                    return "I couldn't verify the agent proposal. No tool was called."
                return "I couldn't read the model response. No tool was called."
            if isinstance(proposal, str):
                self._clear_context()
                if self.trace:
                    print("Agent status   No tool called." if self.separate_agent
                          else "Model step    Text reply. No tool called.")
                return proposal
            request = proposal.as_request()
            if self.trace:
                print("Model step    One function call ready for policy check")
        if request is None:
            self._clear_context()
            return "Which order do you mean? Try 'one family pizza' or 'two family pizzas'."

        # 2. Check the proposed action before logging its arguments or calling it.
        if not is_request_allowed(request) or (offered is not None and request["tool"] not in offered):
            self._clear_context()
            if self.trace:
                print("Policy denied the tool request. No tool called.")
            if isinstance(request, dict) and request.get("tool") == "checkout":
                return "This practice chat cannot place orders."
            return "I can't perform that action."

        # 3. This is the connection point for Yael's tool.
        if self.trace:
            print("Tool request  ", json.dumps(request))
        raw = self.call_tool(request)
        if request["tool"] == "get_order_history":
            self._clear_context()
            return format_history(raw)

        # 4. Confirm the cart update before sharing any result or setting context.
        result = checked_cart_result(raw, request["args"])
        if self.trace:
            print("Tool response ", json.dumps(result))
        if result["ok"]:
            self.state["last_product"] = result["code"]
            self.state["last_action"] = request["tool"]
        else:
            self._clear_context()

        # 5. A second model turn can only suggest wording, never run another tool.
        if self.model is None:
            return cart_replies(result)[0]
        return finish_cart_reply(self.model, proposal, result, trace=self.trace)


def run_chat(chat: PitziChat) -> None:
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


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Offline Pitzi practice chat")
    parser.add_argument("--trace", action="store_true", help="Show tool requests and cart replies")
    parser.add_argument("--show-prompt", action="store_true", help="Print the system prompt and exit")
    parser.add_argument("--show-tools", action="store_true", help="Print the available tool definitions and exit")
    parser.add_argument("--show-response", action="store_true", help="Print one offline function call and exit")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--mock-llm", action="store_true", help="Practice parsing offline model proposals")
    modes.add_argument("--demo-key", action="store_true", help="Use the offline connector with a dummy key")
    modes.add_argument("--separate-agent", action="store_true", help="Run the offline planner in a separate process")
    modes.add_argument("--docker-agent", action="store_true", help="Run the offline planner in local Docker")
    parser.add_argument("--demo-as", choices=DEMO_CUSTOMERS, help="Use an in-memory SQLite cart and order history")
    parser.add_argument("--full-menu", action="store_true", help="Enable all menu items for the demo customer")
    args = parser.parse_args()
    if args.full_menu and (not args.demo_as or args.demo_key or args.mock_llm):
        parser.error("--full-menu requires --demo-as and the standalone planner")
    if args.show_prompt:
        print(SYSTEM_PROMPT)
        raise SystemExit
    if args.show_tools:
        print(json.dumps(get_tool_definitions(include_history=bool(args.demo_as)), indent=2))
        raise SystemExit
    if args.show_response:
        tools = get_tool_definitions(include_history=bool(args.demo_as))
        example = mock_model([{"role": "user", "content": "Two family pizzas"}], False, tools=tools)
        print(json.dumps(example, indent=2))
        raise SystemExit
    print("Pitzi practice mode | Scripted English phrases | Checkout disabled")
    model = mock_model if args.mock_llm else None
    if args.demo_key:
        from pitzi_secrets import demo_connector

        model = demo_connector
        print("Offline demo connector | Dummy key only | No network")
    if args.mock_llm:
        print("Offline mock model | Try 'Could you add two family pizzas to my cart?'")
    if args.separate_agent:
        print("Separate offline planner | Host executes tools | No OS sandbox")
    if args.docker_agent:
        print("Docker planner | Network disabled | Host executes tools")
    if args.demo_as:
        with demo_database() as db:
            session = DemoSession(db, args.demo_as)
            print(f"Demo customer: {args.demo_as.title()} | SQLite cart until exit | Type 'history' for past orders.")
            chat = PitziChat(call_tool=session.call_tool, trace=args.trace, model=model,
                             history_available=True, separate_agent=args.separate_agent, docker_agent=args.docker_agent)
            if args.full_menu:
                from pitzi_menu import MenuChat
                chat = MenuChat(session, chat)
                print("Type menu, 2 Penne Rosa, price Cola, remove rosa, or cart.")
            run_chat(chat)
    else:
        print("Mock cart | Use --demo-as dana or --demo-as noa for the SQLite cart.")
        run_chat(PitziChat(trace=args.trace, model=model, separate_agent=args.separate_agent,
                           docker_agent=args.docker_agent))
