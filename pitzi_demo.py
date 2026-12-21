"""Local practice tools. No login, network, or saved database file."""

from contextlib import closing, contextmanager
from dataclasses import dataclass
from sqlite3 import Connection

from order_tools import run_tool
from orders import checkout, open_database, order_history, set_quantity


DEMO_CUSTOMERS = {"dana": "C001", "noa": "C002"}


@contextmanager
def demo_database():
    """Give both customers a past order in the same temporary database."""
    with closing(open_database(":memory:")) as db:
        for name, quantity in (("dana", 1), ("noa", 2)):
            customer_id = DEMO_CUSTOMERS[name]
            set_quantity(db, customer_id, "pizza", quantity)
            checkout(db, customer_id)
        yield db


def mock_tool(request: dict) -> dict:
    """Keep the original cart exercise independent of order history."""
    if request.get("tool") != "set_quantity":
        return {"ok": False}
    quantity = request["args"]["quantity"]
    examples = {1: 6000, 2: 9000}
    return {"ok": True, "code": "pizza", "quantity": quantity, "total_agorot": examples[quantity]}


@dataclass(frozen=True)
class DemoSession:
    """The demo launcher chooses a customer once, before reading chat text."""

    db: Connection
    customer: str

    def get_order_history(self) -> dict:
        customer_id = DEMO_CUSTOMERS[self.customer]
        rows = order_history(self.db, customer_id)
        return {"ok": True, "orders": [
            {"id": row["id"], "total_agorot": row["total_agorot"]} for row in rows
        ]}

    def call_tool(self, request: dict) -> dict:
        if request.get("tool") == "get_order_history":
            # Reject any extra fields, even when the chat parser is bypassed.
            if request != {"tool": "get_order_history", "args": {}}:
                return {"ok": False}
            return self.get_order_history()
        if request.get("tool") == "set_quantity":
            # The launcher supplies the demo identity separately from Pitzi's request.
            customer_id = DEMO_CUSTOMERS[self.customer]
            return run_tool(self.db, customer_id, request)
        return {"ok": False, "error": "unknown_tool"}
