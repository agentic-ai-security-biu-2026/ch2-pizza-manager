"""Single-customer local presentation. The browser never selects a customer or tool."""

import argparse
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from secrets import token_urlsafe

from pitzi_chat import PitziChat
from pitzi_demo import DemoSession, demo_database


def presentation(db, docker=True):
    session = DemoSession(db, "dana")
    chat = PitziChat(session.call_tool, history_available=True, separate_agent=True, docker_agent=docker)
    page = Path(__file__).with_name("pitzi.html").read_bytes()

    # One shared demo customer. Only the latest review can be confirmed.
    pending = None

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
            nonlocal pending
            host = self.server.server_name_local
            if (self.path not in ("/chat", "/confirm") or self.headers.get("Host") != host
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
            receipt = None
            if self.path == "/confirm":
                if previous and message == previous[0]:
                    receipt = session.confirm_order(previous[1])
                    if receipt["ok"]:
                        chat.reset()
                else:
                    receipt = {"ok": False, "error": "confirmation_required"}
            elif message:
                chat.reply(message)

            displayed = session.review()
            if displayed is None:
                return self.send_data(b"", "text/plain", 403)
            lines, total = displayed
            if lines:
                pending = token_urlsafe(16), displayed
            state = {"messages": chat.messages[-40:], "docker": docker,
                     "quantity": sum(line.quantity for line in lines),
                     "discount": sum(line.discount for line in lines), "total": total,
                     "review_id": pending[0] if pending else None, "receipt": receipt}
            self.send_data(json.dumps(state).encode(), "application/json")
    return LocalChat


def serve(port, docker):
    with demo_database() as db, HTTPServer(("127.0.0.1", port), presentation(db, docker)) as server:
        server.server_name_local = f"127.0.0.1:{server.server_port}"
        print("Pizza Bella | Open http://" + server.server_name_local + " | Stop with Ctrl+C", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--local-process", action="store_true", help="Use a separate process without Docker")
    args = parser.parse_args()
    serve(8765, not args.local_process)
