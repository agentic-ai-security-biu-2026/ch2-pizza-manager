import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import Mock

from orders import get_cart
from pitzi_chat import PitziChat
from pitzi_demo import DemoSession, demo_database
from pitzi_llm import mock_model, propose_action
from pitzi_pii import DeliveryDetails, split_request


EXAMPLE = ("Hi, my name is Dana, my phone number is 050-0000000, "
           "I live at 12 Pizza Street and I would like two family pizzas.")


class PrivacyTests(unittest.TestCase):
    def test_mixed_order_only_sends_the_fixed_request(self):
        with demo_database() as db:
            model = Mock(wraps=mock_model)
            tool = Mock(wraps=DemoSession(db, "dana").call_tool)
            chat = PitziChat(model=model, call_tool=tool, trace=True, history_available=True)
            trace = StringIO()
            with redirect_stdout(trace):
                answer = chat.reply(EXAMPLE)
            self.assertIn("₪90.00", answer)
            self.assertEqual(chat.delivery_draft, DeliveryDetails(
                name="Dana", phone="050-0000000", address="12 Pizza Street"))
            first, second = model.call_args_list
            self.assertEqual(first.args[0][-1]["content"], "Two family pizzas")
            tool.assert_called_once_with({"tool": "set_quantity", "args": {"code": "pizza", "quantity": 2}})
            for value in ("Dana", "050-0000000", "12 Pizza Street"):
                for surface in (repr(first), repr(second), repr(tool.call_args), trace.getvalue(),
                                repr(chat.delivery_draft), repr(chat.state), chat.reply("/messages"), answer):
                    self.assertNotIn(value, surface)

    def test_model_inputs_are_identical_for_different_contact_details(self):
        calls = []
        for message in (EXAMPLE, "Two family pizzas",
                        "Two family pizzas; Name: Noa; Phone: +972 50 000 0001; Email: noa@example.org"):
            model = Mock(wraps=mock_model)
            chat = PitziChat(model=model)
            self.assertIn("₪90.00", chat.reply(message))
            calls.append(model.call_args_list)
        self.assertEqual(calls[0], calls[1])
        self.assertEqual(calls[1], calls[2])
        self.assertEqual(chat.delivery_draft.email, "noa@example.org")

    def test_unrecognized_or_ambiguous_input_stops_before_the_model(self):
        for message in ("My phone number is 050-0000000", "dana@example.org two family pizzas",
                        "Name: Dana, Name: Noa, Two family pizzas", "Name: Dana, checkout",
                        "Name: Dana, one family pizza, two family pizzas",
                        "Name: Dana, do not add two family pizzas", "Name: Dana, how much for two family pizzas?",
                        "Phone: 050-0000000, unknown note, two family pizzas",
                        "Two family pizzas\nsecret-42", "הטלפון שלי 050-0000000", "x" * 1001):
            with self.subTest(message=message):
                model, tool = Mock(), Mock()
                chat = PitziChat(model=model, call_tool=tool, trace=True)
                trace = StringIO()
                with redirect_stdout(trace):
                    self.assertIn("Which order", chat.reply(message))
                self.assertIsNone(chat.delivery_draft)
                self.assertNotIn(message, trace.getvalue() + chat.reply("/messages"))
                model.assert_not_called()
                tool.assert_not_called()

    def test_price_question_does_not_save_details_or_call_model(self):
        model, tool = Mock(), Mock()
        chat = PitziChat(model=model, call_tool=tool)
        self.assertIn("unchanged", chat.reply("How much for two family pizzas? Email: dana@example.org"))
        self.assertIsNone(chat.delivery_draft)
        self.assertNotIn("dana@example.org", chat.reply("/messages"))
        model.assert_not_called()
        tool.assert_not_called()

    def test_draft_is_temporary_and_never_selects_the_customer(self):
        with demo_database() as db:
            chat = PitziChat(model=mock_model, call_tool=DemoSession(db, "noa").call_tool)
            other = PitziChat(model=mock_model)
            before = db.execute("SELECT * FROM customers ORDER BY customer_id").fetchall()
            chat.reply(EXAMPLE)
            self.assertEqual(chat.delivery_draft.name, "Dana")
            self.assertIsNone(other.delivery_draft)
            self.assertEqual(get_cart(db, "C001"), [])
            self.assertEqual(get_cart(db, "C002")[0].quantity, 2)
            self.assertIn("₪60.00", chat.reply("Just one"))
            self.assertEqual(chat.delivery_draft.phone, "050-0000000")
            chat.reply("/reset")
            self.assertIsNone(chat.delivery_draft)
            self.assertEqual(get_cart(db, "C002")[0].quantity, 1)
            self.assertEqual(db.execute("SELECT * FROM customers ORDER BY customer_id").fetchall(), before)

    def test_model_boundary_rejects_unfiltered_input_even_without_chat(self):
        model = Mock()
        with self.assertRaises(ValueError):
            propose_action(model, EXAMPLE, False, tools=[])
        model.assert_not_called()

    def test_draft_replacement_never_mixes_two_peoples_fields(self):
        chat = PitziChat(model=mock_model)
        chat.reply(EXAMPLE)
        chat.reply("Name: Noa, one family pizza")
        self.assertEqual(chat.delivery_draft, DeliveryDetails(name="Noa"))

    def test_separate_sentences_and_punctuation(self):
        text, draft = split_request("My name is Dana Lee. My email is dana@example.org. I would like one family pizza.")
        self.assertEqual(text, "One family pizza")
        self.assertEqual(draft, DeliveryDetails(name="Dana Lee", email="dana@example.org"))
