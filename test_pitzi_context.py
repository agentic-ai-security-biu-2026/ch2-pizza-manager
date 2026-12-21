import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import Mock

from orders import get_cart
from pitzi_chat import PitziChat
from pitzi_demo import DemoSession, demo_database, mock_tool
from pitzi_llm import mock_model


class ModelContextTests(unittest.TestCase):
    def test_previous_orders_and_messages_stay_local_in_both_rounds(self):
        with demo_database() as db:
            model = Mock(wraps=mock_model)
            chat = PitziChat(call_tool=DemoSession(db, "dana").call_tool, model=model,
                             history_available=True)
            chat.reply("A private note: local-only-42")
            order = chat.reply("history")
            self.assertEqual(order, "Order #1 — ₪60.00")
            model.reset_mock()
            self.assertIn("₪90.00", chat.reply("Two family pizzas"))
            self.assertEqual(model.call_count, 2)
            transcript = chat.reply("/messages")
            self.assertNotIn("local-only-42", transcript)
            for value in ("Order #1", "₪60.00"):
                self.assertIn(value, transcript)
            for invocation in model.call_args_list:
                for value in ("local-only-42", "Order #1", "₪60.00"):
                    self.assertNotIn(value, repr(invocation))

    def test_different_customers_same_request_and_result_give_identical_model_inputs(self):
        with demo_database() as db:
            inputs = []
            for customer in ("dana", "noa"):
                model = Mock(wraps=mock_model)
                chat = PitziChat(call_tool=DemoSession(db, customer).call_tool, model=model,
                                 history_available=True)
                chat.reply("history")
                model.reset_mock()
                chat.reply("Two family pizzas")
                self.assertEqual(model.call_count, 2)
                inputs.append(model.call_args_list)
            self.assertEqual(*inputs)

    def test_followup_gets_one_flag_and_never_repeats_the_previous_turn(self):
        model = Mock(wraps=mock_model)
        chat = PitziChat(model=model)
        previous = "I'm having three friends over tonight. Could you add two family pizzas to my cart?"
        answer = chat.reply(previous)
        self.assertIn("₪90.00", answer)
        model.reset_mock()
        self.assertIn("₪60.00", chat.reply("Actually, make it just one!"))
        first, second = model.call_args_list
        self.assertIs(first.args[1], True)
        self.assertIs(second.args[1], False)
        self.assertNotIn("three friends", repr(model.call_args_list))
        self.assertNotIn(answer, repr(model.call_args_list))
        self.assertNotIn("Actually, make it just one!", repr(second))
        self.assertNotIn("three friends", chat.reply("/messages"))
        self.assertIn("Could you add two family pizzas to my cart?", chat.reply("/messages"))

    def test_unrelated_turn_gets_no_hint_and_clears_the_last_product(self):
        for text in ("hello", "history", "checkout", "Some pizza please", "How much for a pizza?"):
            with self.subTest(text=text):
                model = Mock(wraps=mock_model)
                tool = Mock(wraps=mock_tool)
                chat = PitziChat(model=model, call_tool=tool)
                chat.reply("Two family pizzas")
                model.reset_mock()
                chat.reply(text)
                self.assertIn("Which order", chat.reply("Just one"))
                for invocation in model.call_args_list:
                    self.assertIs(invocation.args[1], False)
                tool.assert_called_once()

    def test_private_current_text_stays_out_of_both_rounds_and_trace(self):
        text = "I'm having three friends over tonight. Could you add two family pizzas to my cart?"
        model = Mock(wraps=mock_model)
        chat = PitziChat(model=model, trace=True)
        output = StringIO()
        with redirect_stdout(output):
            chat.reply(text)
        first, second = model.call_args_list
        self.assertEqual(first.args[0][-1]["content"], "Could you add two family pizzas to my cart?")
        self.assertNotIn("three friends", repr(second))
        self.assertNotIn("three friends", output.getvalue())

    def test_reset_clears_chat_and_hint_but_leaves_saved_cart(self):
        with demo_database() as db:
            model = Mock(wraps=mock_model)
            chat = PitziChat(model=model, call_tool=DemoSession(db, "dana").call_tool)
            chat.reply("Two family pizzas")
            model.reset_mock()
            chat.reply("/reset")
            self.assertEqual(chat.reply("/messages"), "No messages yet.")
            model.assert_not_called()
            self.assertIn("Which order", chat.reply("Just one"))
            model.assert_called_once()
            self.assertIs(model.call_args.args[1], False)
            self.assertEqual(get_cart(db, "C001")[0].quantity, 2)
