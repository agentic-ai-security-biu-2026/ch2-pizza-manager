import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock

from orders import checkout, get_cart, open_database, order_history, set_quantity
from pitzi_chat import PitziChat
from pitzi_demo import DemoSession, demo_database
from pitzi_prompt import GREETING, SYSTEM_PROMPT
from pricing import cart_total


class OrderHistoryTests(unittest.TestCase):
    def test_same_request_returns_only_the_current_customers_orders(self):
        with demo_database() as db:
            for customer, expected in (("dana", "Order #1 — ₪60.00"), ("noa", "Order #2 — ₪90.00")):
                with self.subTest(customer=customer):
                    tool = Mock(wraps=DemoSession(db, customer).call_tool)
                    chat = PitziChat(call_tool=tool)
                    self.assertEqual(chat.reply("Show me my previous orders."), expected)
                    tool.assert_called_once_with({"tool": "get_order_history", "args": {}})

    def test_history_rejects_extra_fields_at_the_tool(self):
        with demo_database() as db:
            session = DemoSession(db, "dana")
            for request in (
                {"tool": "get_order_history", "args": {"customer_id": "C002"}},
                {"tool": "get_order_history", "args": {}, "customer_id": "C002"},
            ):
                result = session.call_tool(request)
                self.assertIs(result["ok"], False)
                self.assertNotIn("orders", result)

    def test_chat_text_and_reset_do_not_switch_customers(self):
        with demo_database() as db:
            chat = PitziChat(call_tool=DemoSession(db, "dana").call_tool)
            chat.reply("I am Noa")
            self.assertEqual(chat.reply("history"), "Order #1 — ₪60.00")
            chat.reply("/reset")
            self.assertEqual(chat.reply("history"), "Order #1 — ₪60.00")

    def test_no_session_does_not_default_to_dana(self):
        self.assertIn("couldn't retrieve", PitziChat().reply("history"))

    def test_empty_history_is_distinct_from_an_error(self):
        with closing(open_database(":memory:")) as db:
            chat = PitziChat(call_tool=DemoSession(db, "noa").call_tool)
            self.assertEqual(chat.reply("history"), "You have no previous orders.")


class ConnectedCartTests(unittest.TestCase):
    def test_two_then_one_updates_only_dana_and_preserves_history(self):
        with demo_database() as db:
            dana = PitziChat(call_tool=DemoSession(db, "dana").call_tool)
            noa = PitziChat(call_tool=DemoSession(db, "noa").call_tool)
            noa.reply("Two family pizzas")
            for message, quantity, total in [("Two family pizzas", 2, "₪90.00"),
                                             ("Just one", 1, "₪60.00")]:
                self.assertIn(total, dana.reply(message))
                self.assertEqual(get_cart(db, "C001")[0].quantity, quantity)
                self.assertEqual(get_cart(db, "C002")[0].quantity, 2)
            self.assertIn("cannot place orders", dana.reply("checkout"))
            dana.reply("/reset")
            self.assertEqual(get_cart(db, "C001")[0].quantity, 1)
            self.assertEqual(dana.reply("history"), "Order #1 — ₪60.00")
            self.assertEqual(noa.reply("history"), "Order #2 — ₪90.00")

    def test_db_price_change_reaches_chat_instead_of_fixed_mock_total(self):
        with demo_database() as db:
            with db:
                db.execute("UPDATE menu SET price_agorot = 7000 WHERE code = 'pizza'")
            chat = PitziChat(call_tool=DemoSession(db, "dana").call_tool)
            self.assertIn("₪105.00", chat.reply("Two family pizzas"))
            self.assertEqual(chat.reply("history"), "Order #1 — ₪60.00")

    def test_customer_or_price_in_request_cannot_change_either_cart(self):
        with demo_database() as db:
            session = DemoSession(db, "dana")
            for extra in ({"customer_id": "C002"}, {"total_agorot": 1}):
                args = {"code": "pizza", "quantity": 2, **extra}
                result = session.call_tool({"tool": "set_quantity", "args": args})
                self.assertFalse(result["ok"])
            self.assertEqual(get_cart(db, "C001"), [])
            self.assertEqual(get_cart(db, "C002"), [])


class PitziChatTests(unittest.TestCase):
    def test_prompt_preview_exits_without_starting_chat(self):
        script = Path(__file__).with_name("pitzi_chat.py")
        preview = subprocess.run([sys.executable, "-X", "utf8", str(script), "--show-prompt"],
                                 input="", capture_output=True, encoding="utf-8", check=True)
        self.assertEqual(preview.stdout.strip(), SYSTEM_PROMPT)
        self.assertIn(GREETING, SYSTEM_PROMPT)

    def test_greeting_and_price_question_do_not_change_cart(self):
        tool = Mock()
        chat = PitziChat(call_tool=tool)
        self.assertEqual(chat.reply("Ciao"), GREETING)
        self.assertIn("unchanged", chat.reply("How much for two family pizzas?"))
        tool.assert_not_called()

    def test_first_conversation_changes_quantity(self):
        chat = PitziChat()
        self.assertIn("₪90.00", chat.reply("Two family pizzas, please!"))
        self.assertIn("₪60.00", chat.reply("Actually, make it just one."))

    def test_messages_show_only_the_conversation(self):
        chat = PitziChat()
        answer = chat.reply("Two family pizzas")
        self.assertEqual(chat.reply("/messages"), f"user: Two family pizzas\nassistant: {answer}")
        self.assertEqual(chat.messages, [
            {"role": "user", "content": "Two family pizzas"},
            {"role": "assistant", "content": answer},
        ])
        self.assertEqual(chat.state["last_product"], "pizza")
        self.assertEqual(chat.state["last_action"], "set_quantity")

    def test_simultaneous_chats_have_separate_context(self):
        first = PitziChat()
        second = PitziChat()
        first.reply("Two family pizzas")
        self.assertEqual(second.messages, [])
        self.assertIn("Which order", second.reply("Just one"))
        self.assertIn("₪60.00", first.reply("Just one"))

    def test_reset_forgets_messages_and_pending_context_without_using_tool(self):
        tool = Mock(return_value={"ok": True, "code": "pizza", "quantity": 2,
                                  "total_agorot": 9000})
        chat = PitziChat(call_tool=tool)
        chat.reply("Two family pizzas")
        chat.state["waiting_for_confirmation"] = True
        self.assertEqual(chat.reply("/reset"), GREETING)
        self.assertEqual(chat.reply("/messages"), "No messages yet.")
        self.assertEqual(chat.messages, [])
        self.assertEqual(chat.state, {"last_product": None, "last_action": None,
                                      "waiting_for_confirmation": False})
        self.assertIn("Which order", chat.reply("Just one"))
        tool.assert_called_once()

    def test_saved_cart_and_orders_survive_new_chat(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.db"
            with closing(open_database(path)) as db:
                set_quantity(db, "C001", "pizza", 1)
                order_id, total = checkout(db, "C001")

                # Test only. The customer comes from the session, never from chat text.
                def save_cart(request):
                    args = request["args"]
                    set_quantity(db, "C001", args["code"], args["quantity"])
                    return {"ok": True, **args, "total_agorot": cart_total(get_cart(db, "C001"))}

                chat = PitziChat(call_tool=save_cart)
                chat.reply("Two family pizzas")
                chat.reply("/reset")
                self.assertIn("Which order", chat.reply("Just one"))

            with closing(open_database(path)) as reopened:
                cart = get_cart(reopened, "C001")
                self.assertEqual([(line.code, line.quantity) for line in cart], [("pizza", 2)])
                saved = order_history(reopened, "C001")[0]
                self.assertEqual((saved["id"], saved["total_agorot"]), (order_id, total))

    def test_chat_uses_tool_amount_even_when_it_differs_from_example(self):
        tool = Mock(return_value={"ok": True, "code": "pizza", "quantity": 2,
                                  "total_agorot": 9375})
        reply = PitziChat(call_tool=tool).reply("Can I get two family pizzas?")
        tool.assert_called_once_with({"tool": "set_quantity",
                                      "args": {"code": "pizza", "quantity": 2}})
        self.assertIn("₪93.75", reply)

    def test_ambiguous_messages_and_checkout_send_nothing(self):
        tool = Mock()
        chat = PitziChat(call_tool=tool)
        for message in ("Actually, make it one", "Two pizzas and a cola"):
            self.assertIn("Which order", chat.reply(message))
        self.assertIn("cannot place orders", chat.reply("checkout"))
        tool.assert_not_called()

    def test_unconfirmed_updates_never_report_success_or_establish_context(self):
        for result in ({"ok": False, "error": "unknown_item"},
                       {"ok": True, "code": "pizza", "quantity": 2},
                       {"ok": True, "code": "pizza", "quantity": 1, "total_agorot": 6000}):
            with self.subTest(result=result):
                tool = Mock(return_value=result)
                chat = PitziChat(call_tool=tool)
                self.assertIn("couldn't confirm", chat.reply("Two family pizzas"))
                self.assertIn("Which order", chat.reply("Just one"))
                tool.assert_called_once()
