"""Single-customer local presentation. The browser never selects a customer or tool."""

import argparse
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from secrets import token_urlsafe

from pitzi_chat import PitziChat
from pitzi_menu import MenuChat
from pitzi_nebius import Nebius, ProviderError
from pitzi_policy import MAX_QUANTITY
from pricing import quote
from pitzi_demo import DemoSession, demo_database


def presentation(db, docker=True, provider=None):
    session = DemoSession(db, "dana")
    chat = PitziChat(session.call_tool, history_available=True, separate_agent=True, docker_agent=docker)
    chat = MenuChat(session, chat, provider)
    page = Path(__file__).with_name("pitzi.html").read_bytes()

    # One shared demo customer. Only the latest review can be confirmed.
    pending = None
    proposed = None

    class LocalChat(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send_data(self, content, mime, status=200):
            self.send_response(status)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Frame-Options", "DENY")
            self.end_headers()
            self.wfile.write(content)

        def do_GET(self):
            if self.headers.get("Host") != self.server.server_name_local or self.path != "/":
                return self.send_data(b"", "text/plain", 404)
            self.send_data(page, "text/html")

        def do_POST(self):
            nonlocal pending, proposed
            host = self.server.server_name_local
            if (self.path not in ("/chat", "/confirm", "/quantity", "/topping", "/apply") or self.headers.get("Host") != host
                    or self.headers.get("Origin") != "http://" + host
                    or self.headers.get_content_type() != "application/json"):
                return self.send_data(b"", "text/plain", 403)
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 8192:
                    raise ValueError
                message = json.loads(self.rfile.read(size))
                if not isinstance(message, str) or len(message) > 1000:
                    raise ValueError
            except (ValueError, RecursionError):
                return self.send_data(b"", "text/plain", 400)
            previous, pending = pending, None
            prior, proposed = proposed, None
            receipt = None
            if self.path != "/chat":
                chat.studio.pending = None
                chat.category_choice = None
                chat.recommendation_active = False
                chat.recommendation_category = None
            if self.path != "/apply":
                chat.suggestion = None
            if self.path == "/confirm":
                if previous and message == previous[0]:
                    receipt = session.confirm_order(previous[1])
                    if receipt["ok"]:
                        chat.reset()
                else:
                    receipt = {"ok": False, "error": "confirmation_required"}
            elif self.path == "/apply":
                if prior and prior == message:
                    chat.reply("apply change")
                else:
                    chat.suggestion = None
                    chat.record("Apply change", "Suggestion expired. Please try again.")
            elif self.path == "/quantity":
                parts = message.split()
                if len(parts) != 2 or not parts[1].isascii() or not parts[1].isdigit():
                    return self.send_data(b"", "text/plain", 400)
                code, number = parts
                request = {"tool": "set_quantity", "args": {"code": code, "quantity": int(number)}}
                chat.record("Menu selection", chat.change(request))
            elif self.path == "/topping":
                parts = message.split()
                if len(parts) == 3:
                    parts.append("1")
                if len(parts) != 4 or not parts[3].isascii() or not parts[3].isdigit():
                    return self.send_data(b"", "text/plain", 400)
                result = session.customize(*parts[:3], unit=int(parts[3]))
                chat.record("Pizza toppings", "Toppings updated." if result["ok"]
                            else "Check your pizza and topping selection.")
            elif message:
                chat.reply(message)
            if chat.suggestion:
                proposed = token_urlsafe(16)

            displayed = session.review()
            if displayed is None:
                return self.send_data(b"", "text/plain", 403)
            lines, total = displayed
            if lines and not proposed:
                pending = token_urlsafe(16), displayed
            items = [{"code": line.code, "name": line.name, "quantity": line.quantity,
                      "total": line.total,
                      "unit_totals": [line.unit_total(i) for i in range(1, line.quantity + 1)]
                      if chat.items[line.code]["can_customize"] else [],
                      "extras": [
                          {"code": t.code, "name": t.name, "side": t.side, "price": t.price, "unit": t.unit}
                          for t in line.toppings]} for line in lines]
            state = {"pizza_keys": chat.studio.sync(lines), "lines": items, "menu": list(chat.items.values()), "toppings": chat.toppings,
                     "limit": MAX_QUANTITY, "suggestion": proposed,
                     "model": provider.model if provider else None,
                     "remaining": provider.remaining if provider else None,
                     "messages": chat.messages[-40:], "docker": docker,
                     "quantity": sum(line.quantity for line in lines),
                     "discount": sum(line.discount for line in lines) + quote(lines).combo,
                     "total": total,
                     "review_id": pending[0] if pending else None, "receipt": receipt}
            self.send_data(json.dumps(state).encode(), "application/json")
    return LocalChat


def serve(port, docker, provider=None):
    with demo_database() as db, HTTPServer(("127.0.0.1", port), presentation(db, docker, provider)) as server:
        server.server_name_local = f"127.0.0.1:{server.server_port}"
        print("Pizza Bella | Open http://" + server.server_name_local + " | Stop with Ctrl+C", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--local-process", action="store_true", help="Use a separate process without Docker")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--nebius-model", help="Opt in with an exact model ID supporting tool calls")
    parser.add_argument("--max-calls", type=int, default=1)
    args = parser.parse_args()
    if args.nebius_model and args.local_process:
        parser.error("Use Docker with Nebius.")
    try:
        provider = Nebius(args.nebius_model, args.max_calls) if args.nebius_model else None
    except (ProviderError, OSError) as error:
        parser.error(str(error))
    serve(args.port, not args.local_process, provider)
