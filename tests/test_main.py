import io
import unittest
from contextlib import redirect_stderr
from unittest import mock

from bridge.config import BridgeConfig
from bridge.main import _stop_ws, main


def make_config(**overrides):
    values = {
        "ws_url": "ws://127.0.0.1:21213/",
        "rcon_host": "127.0.0.1",
        "rcon_port": 25575,
        "rcon_password": "secret",
        "allowed_events": frozenset({"chat"}),
        "command_map": {"chat": "say hi"},
        "dry_run": True,
        "dedupe_window_s": 1.0,
        "reconnect_base_s": 1.0,
        "reconnect_max_s": 8.0,
        "log_all": False,
    }
    values.update(overrides)
    return BridgeConfig(**values)


class FakeWS:
    def __init__(self):
        self.stop_calls = 0

    def stop(self):
        self.stop_calls += 1


class TestMain(unittest.TestCase):
    def test_stop_ws_usa_stop_publico(self):
        ws = FakeWS()
        _stop_ws(ws)
        self.assertEqual(ws.stop_calls, 1)

    def test_main_keyboard_interrupt_chama_stop_publico(self):
        ws = mock.Mock()

        with mock.patch("bridge.main.load_config", return_value=make_config()), mock.patch(
            "bridge.main.TikFinityWS", return_value=ws
        ):
            ws.run.side_effect = KeyboardInterrupt
            code = main(["--config", "config.toml", "--dry-run"])

        self.assertEqual(code, 0)
        ws.stop.assert_called_once()

    def test_main_config_error_retorna_1(self):
        err = io.StringIO()
        with mock.patch("bridge.main.load_config", side_effect=ValueError("bad")), redirect_stderr(err):
            code = main(["--config", "bad.toml"])
        self.assertEqual(code, 1)
        self.assertIn("config error: bad", err.getvalue())


if __name__ == "__main__":
    unittest.main()
