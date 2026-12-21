import json
import os
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from zipfile import ZipFile

from orders import get_cart
from pitzi_agent import plan
from pitzi_chat import PitziChat
from pitzi_demo import DemoSession, demo_database, mock_tool
from pitzi_runner import build_agent, run_agent


TURN = {"message": "Two family pizzas", "pizza_followup": False, "history_available": True}
REQUEST = {"tool": "set_quantity", "args": {"code": "pizza", "quantity": 2}}


class SeparateAgentTests(unittest.TestCase):
    def test_exact_archive_contents(self):
        with TemporaryDirectory() as folder:
            target = Path(folder) / "pitzi.pyz"
            build_agent(target)
            with ZipFile(target) as archive:
                self.assertCountEqual(archive.namelist(), [
                    "__main__.py", "pitzi_context.py", "pitzi_llm.py", "pitzi_pii.py",
                    "pitzi_policy.py", "pitzi_prompt.py", "pitzi_response.py",
                    "pitzi_result.py", "pitzi_tools.py",
                ])
                source = Path(__file__).with_name("pitzi_agent.py")
                self.assertEqual(archive.read("__main__.py"), source.read_bytes())

    def test_only_filtered_request_and_flags_cross_process_boundary(self):
        chat = PitziChat(separate_agent=True, history_available=True)
        text = "Name: Dana, Phone: 050-0000000, Two family pizzas"
        with patch.dict(os.environ, {"PITZI_DEMO_API_KEY": "fake-test-marker"}), \
                patch("pitzi_runner.subprocess.run", wraps=subprocess.run) as process:
            self.assertIn("₪90.00", chat.reply(text))
        process.assert_called_once()
        options = process.call_args.kwargs
        self.assertEqual(json.loads(options["input"]), TURN)
        self.assertLessEqual(set(options["env"]), {"SYSTEMROOT"})
        self.assertNotIn("fake-test-marker", repr(process.call_args))
        self.assertFalse(Path(options["cwd"]).exists())
        self.assertEqual(chat.delivery_draft.name, "Dana")

    def test_new_worker_each_turn_keeps_identity_prices_and_cart_on_host(self):
        with demo_database() as db:
            with db:
                db.execute("UPDATE menu SET price_agorot = 7000 WHERE code = 'pizza'")
            tool = Mock(wraps=DemoSession(db, "dana").call_tool)
            chat = PitziChat(call_tool=tool, separate_agent=True, history_available=True)
            self.assertIn("₪105.00", chat.reply("Two family pizzas"))
            tool.assert_called_once_with(REQUEST)
            self.assertIn("₪70.00", chat.reply("Just one"))
            self.assertEqual(get_cart(db, "C001")[0].quantity, 1)
            self.assertEqual(get_cart(db, "C002"), [])
            self.assertEqual(chat.reply("history"), "Order #1 — ₪60.00")
            self.assertEqual(tool.call_count, 3)

    def test_no_side_effect_for_ambiguous_denied_and_unavailable_actions(self):
        tool = Mock()
        chat = PitziChat(call_tool=tool, separate_agent=True)
        self.assertIn("cannot place orders", chat.reply("checkout"))
        self.assertIn("Which order", chat.reply("Just one"))
        self.assertIn("isn't available", chat.reply("history"))
        chat = PitziChat(call_tool=tool, separate_agent=True, history_available=True)
        self.assertIn("one action", chat.reply("Two family pizzas and show my orders"))
        tool.assert_not_called()

    def test_agent_rejects_extra_fields_and_raw_text(self):
        for bad in ({"customer_id": "C002"}, {"price": 1}, {"message": "Name: Dana, Two family pizzas"},
                    {"pizza_followup": 1}, {"history_available": "true"}):
            self.assertEqual(plan({**TURN, **bad}), {"status": "invalid"})
        with patch("pitzi_runner.run_worker") as worker, self.assertRaises(ValueError):
            run_agent("Name: Dana, Two family pizzas", False, history_available=True)
        worker.assert_not_called()

    def test_host_rechecks_policy_and_intent_even_if_worker_disagrees(self):
        for bad in ({"tool": "checkout", "args": {}}, {"tool": "get_order_history", "args": {}},
                    {**REQUEST, "customer_id": "C002"}, {**REQUEST, "args": {**REQUEST["args"], "price": 1}},
                    {**REQUEST, "args": {"code": "pizza", "quantity": 1}}):
            with self.subTest(request=bad):
                tool = Mock()
                chat = PitziChat(call_tool=tool, separate_agent=True, history_available=True)
                reply = {"call_id": "call_demo_1", "request": bad}
                with patch("pitzi_runner.run_worker", return_value=reply):
                    self.assertIn("No tool", chat.reply("Two family pizzas"))
                tool.assert_not_called()

    def test_timeout_or_malformed_output_never_retries_or_uses_local_planner(self):
        for outcome in (subprocess.TimeoutExpired("planner", 5),
                        subprocess.CompletedProcess([], 0, stdout='{"status":"a","status":"denied"}'),
                        subprocess.CompletedProcess([], 0, stdout="not JSON")):
            tool = Mock()
            chat = PitziChat(call_tool=tool, separate_agent=True)
            with patch("pitzi_runner.subprocess.run", side_effect=[outcome]) as process:
                self.assertIn("No tool", chat.reply("Two family pizzas"))
            process.assert_called_once()
            tool.assert_not_called()
