import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock

from pitzi_chat import PitziChat
from pitzi_prompt import GREETING, SYSTEM_PROMPT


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
