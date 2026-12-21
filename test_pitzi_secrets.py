import os
import secrets
import stat
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import pitzi_secrets as connector
from pitzi_chat import PitziChat
from pitzi_demo import mock_tool
from pitzi_llm import mock_completion, mock_model


def dummy_key():
    return "pitzi-demo-" + secrets.token_hex(16)


class DemoKeyTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / ".env.pitzi-demo"
        location = patch.object(connector, "DEMO_FILE", self.path)
        location.start()
        self.addCleanup(location.stop)
        env = patch.dict(os.environ, {"NEBIUS_API_KEY": dummy_key()}, clear=True)
        env.start()
        self.addCleanup(env.stop)

    def test_file_is_private_and_never_overwritten(self):
        connector.create_demo_file()
        original = self.path.read_bytes()
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)
        with self.assertRaises(FileExistsError):
            connector.create_demo_file()
        self.assertEqual(self.path.read_bytes(), original)
        self.assertIn("₪90.00", PitziChat(model=connector.demo_connector).reply("Two family pizzas"))

    @patch("socket.socket", side_effect=AssertionError("Unexpected network access"))
    def test_header_only_in_transport_for_both_rounds(self, network):
        key = dummy_key()
        os.environ[connector.DEMO_VARIABLE] = key
        tool = Mock(wraps=mock_tool)
        chat = PitziChat(model=connector.demo_connector, trace=True, call_tool=tool)
        output = StringIO()
        with patch.object(connector, "_offline_endpoint", wraps=connector._offline_endpoint) as endpoint, \
                patch.object(connector, "mock_model", wraps=mock_model) as model, redirect_stdout(output):
            answer = chat.reply("Two family pizzas")
        self.assertEqual(endpoint.call_count, 2)
        for invocation in endpoint.call_args_list:
            self.assertTrue(invocation.args[0] == {"Authorization": "Bearer " + key})
        self.assertEqual(model.call_count, 2)
        tool.assert_called_once()
        network.assert_not_called()
        self.assertIn("₪90.00", answer)
        for surface in (model.call_args_list, tool.call_args_list, vars(chat), answer,
                        chat.reply("/messages"), output.getvalue()):
            self.assertFalse(key in str(surface) or "Bearer " in str(surface))

    def test_real_variable_alone_never_enables_the_demo(self):
        tool = Mock()
        with patch.object(connector, "_offline_endpoint") as endpoint:
            chat = PitziChat(model=connector.demo_connector, call_tool=tool)
            self.assertIn("No tool", chat.reply("Two family pizzas"))
            endpoint.assert_not_called()
            tool.assert_not_called()

    def test_invalid_override_never_falls_back_to_file_or_echoes_input(self):
        connector.create_demo_file()
        for value in ("", "  ", "unexpected-private-value", dummy_key() + "\nextra"):
            os.environ[connector.DEMO_VARIABLE] = value
            output = StringIO()
            tool = Mock()
            chat = PitziChat(model=connector.demo_connector, trace=True, call_tool=tool)
            with redirect_stdout(output):
                self.assertIn("No tool", chat.reply("Two family pizzas"))
            if value.strip():
                self.assertFalse(value in output.getvalue() + chat.reply("/messages"))
            tool.assert_not_called()

    def test_file_accepts_one_demo_assignment_only(self):
        for content in (b"", b"\xff", b"NEBIUS_API_KEY=ignored", b"PITZI_DEMO_API_KEY=invalid",
                        (connector.DEMO_VARIABLE + "=" + dummy_key() + "\nOTHER=value").encode()):
            self.path.write_bytes(content)
            with self.assertRaises(connector.DemoKeyError):
                connector.demo_connector([], False, tools=[])

    def test_key_loss_after_update_uses_local_result_without_retry(self):
        connector.create_demo_file()

        def update(request):
            self.path.unlink()
            return mock_tool(request)

        tool = Mock(side_effect=update)
        chat = PitziChat(model=connector.demo_connector, call_tool=tool)
        self.assertEqual(chat.reply("Two family pizzas"), "Your cart has 2 family pizzas. Total ₪90.00.")
        tool.assert_called_once()

    def test_endpoint_echo_or_transport_error_does_not_reach_user(self):
        key = dummy_key()
        os.environ[connector.DEMO_VARIABLE] = key
        with patch.object(connector, "_offline_endpoint",
                          side_effect=[mock_completion(content=key), OSError(key)]):
            chat = PitziChat(model=connector.demo_connector, trace=True)
            output = StringIO()
            with redirect_stdout(output):
                for _ in range(2):
                    self.assertIn("No tool", chat.reply("Two family pizzas"))
            self.assertFalse(key in output.getvalue() + chat.reply("/messages"))

    def test_existing_mock_needs_no_secret(self):
        with patch.object(connector, "_read_demo_key") as read:
            chat = PitziChat(model=mock_model)
            self.assertIn("₪90.00", chat.reply("Two family pizzas"))
            read.assert_not_called()
