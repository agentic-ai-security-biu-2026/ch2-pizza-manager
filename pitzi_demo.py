"""Local practice tools. No login, network, or saved database file."""

from contextlib import closing, contextmanager
from secrets import token_urlsafe
from sqlite3 import Connection

from order_service import OrderService
from pitzi_policy import is_request_allowed
from orders import checkout, open_database, set_quantity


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


class DemoSession:
    """Host-side adapter. Only call_tool is given to the chat dispatcher."""

    def __init__(self, db: Connection, customer: str):
        self._key = token_urlsafe(32)
        self._service = OrderService(db, self._key)
        self._token = self._service.start_demo_session(DEMO_CUSTOMERS[customer])

    def call_tool(self, request: dict) -> dict:
        if not is_request_allowed(request):
            return {"ok": False, "error": "forbidden"}
        return self._service.call(self._key, request, session=self._token)

    def review(self):
        return self._service.review(self._token)

    def confirm_order(self, displayed) -> dict:
        """Only the host UI can approve the cart it actually displayed."""
        if not self._service.confirm(self._token, displayed):
            return {"ok": False, "error": "confirmation_required"}
        return self._service.call(self._key, {"tool": "checkout", "args": {}},
                                  session=self._token)
