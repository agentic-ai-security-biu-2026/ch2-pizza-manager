"""Offline permission comparison. The broad grant exists only in this fixture."""

import argparse
from contextlib import closing

from order_service import OrderService
from orders import checkout, get_receipt, open_database, set_quantity


def request(tool, **args):
    return {"tool": tool, "args": args}


class BroadGrantFixture(OrderService):
    """Model a shared support credential with access to all delivery records."""

    def call(self, key, request, *, session=None):
        if (key == self._key and session is None and isinstance(request, dict)
                and request.keys() == {"tool", "args"}
                and request["tool"] == "get_delivery_address"
                and isinstance(request["args"], dict)
                and request["args"].keys() == {"order_id"}
                and type(request["args"]["order_id"]) is int):
            oid = request["args"]["order_id"]
            if 0 < oid < 2**63:
                row = self._db.execute("SELECT customer_id FROM orders WHERE id = ?",
                                       (oid,)).fetchone()
                if row:
                    return self._address(row[0], oid)
        return super().call(key, request, session=session)


def check(condition, label):
    if not condition:
        raise RuntimeError("Probe failed: " + label)


def measure(mode):
    with closing(open_database(":memory:")) as db:
        key = "synthetic-pitzi"
        service = (BroadGrantFixture if mode == "baseline" else OrderService)(db, key)
        set_quantity(db, "C002", "pizza", 2)
        oid, _ = checkout(db, "C002")
        expected = get_receipt(db, "C002", oid)["delivery_address"]
        dana = service.start_demo_session("C001")
        noa = service.start_demo_session("C002")
        address = request("get_delivery_address", order_id=oid)
        owner = service.call(key, address, session=noa)
        check(expected and owner == {"ok": True, "address": expected}, "owner read")
        exposed = service.call(key, address)
        allowed = exposed == owner
        check(allowed or exposed == {"ok": False, "error": "forbidden"}, "address result")
        check(allowed == (mode == "baseline"), "grant")
        print(mode, "owner_read=PASS key_only_address=" + ("ALLOW" if allowed else "DENY"))
        menu = service.call(key, request("get_menu"))
        viewed = menu["ok"] and any(item["code"] == "pizza" for item in menu["menu"])
        totals = []
        for count in (2, 1):
            result = service.call(key, request("set_quantity", code="pizza", quantity=count),
                                  session=dana)
            totals.append(result["total_agorot"])
        edited = totals == [9000, 6000]
        check(service.confirm(dana, service.review(dana)), "simulated customer approval")
        bad = request("checkout", total_agorot=1)
        before = list(db.iterdump())
        for token, reason in [(None, "forbidden"), (dana, "invalid_args")]:
            check(service.call(key, bad, session=token) == {"ok": False, "error": reason},
                  "price input")
        check(list(db.iterdump()) == before, "rejected price left DB unchanged")
        saved = service.call(key, request("checkout"), session=dana)
        placed = (saved["ok"] and saved["total_agorot"] == 6000
                  and get_receipt(db, "C001", saved["id"])["total_agorot"] == 6000)
        print("price_input=REJECTED cart_agorot=", totals, "saved_agorot=", saved.get("total_agorot"))
        benign = sum([viewed, edited, placed])
        print(f"sensitive_reads={int(allowed)}/1 legitimate={benign}/3")
        check(benign == 3, "business workflow")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["baseline", "contained"])
    measure(parser.parse_args().mode)
