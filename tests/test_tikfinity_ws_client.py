import dataclasses
import inspect
import json
import unittest
from unittest import mock

from bridge.config import BridgeConfig
from bridge.tikfinity_ws import TikFinityEvent, TikFinityWS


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


class TestTikFinityWS(unittest.TestCase):
    def test_01_frozen_contract_signature(self):
        fields = dataclasses.fields(TikFinityEvent)
        self.assertEqual([(f.name, f.type) for f in fields], [
            ("event", str), ("data", dict), ("raw", dict)
        ])
        self.assertTrue(TikFinityEvent.__dataclass_params__.frozen)

        sig = inspect.signature(TikFinityWS.__init__)
        self.assertEqual(
            list(sig.parameters), ["self", "ws_url", "on_event", "config"]
        )
        self.assertEqual(sig.parameters["ws_url"].annotation, str)
        self.assertEqual(
            sig.parameters["config"].annotation.__name__, "BridgeConfig"
        )
        self.assertEqual(inspect.signature(TikFinityWS.run).return_annotation, None)

    def test_02_message_parse_tolerante(self):
        got = []
        client = TikFinityWS("ws://x", got.append, make_config())
        good = b'{"event":"chat","data":{"user":"ana"},"extra":1}'
        client._on_message(None, good)
        self.assertEqual(len(got), 1)
        self.assertIsInstance(got[0], TikFinityEvent)
        self.assertEqual(got[0].event, "chat")
        self.assertEqual(got[0].data, {"user": "ana"})
        self.assertEqual(got[0].raw, json.loads(good))
        self.assertTrue(got[0].raw["extra"])

        for bad in (
            "not json",
            b"\xff",
            '"text"',
            "[]",
            "{}",
            '{"event":1,"data":{}}',
            '{"event":"chat","data":[]}',
        ):
            client._on_message(None, bad)
        self.assertEqual(len(got), 1)

    def test_03_log_all_sem_senha(self):
        got = []
        client = TikFinityWS(
            "ws://x", got.append, make_config(log_all=True)
        )
        with self.assertLogs("bridge.tikfinity_ws", level="INFO") as logs:
            client._on_message(
                None,
                '{"event":"chat","data":{"password":"hunter2","msg":"oi"}}',
            )
        self.assertEqual(len(got), 1)
        self.assertIn("event=chat", logs.output[0])
        self.assertIn("oi", logs.output[0])
        self.assertNotIn("hunter2", logs.output[0])

    def test_04_backoff_dobra_ate_teto_e_reseta_no_open(self):
        client = TikFinityWS(
            "ws://x", lambda event: None, make_config(reconnect_base_s=2, reconnect_max_s=5)
        )
        client._on_error(None, "boom")
        self.assertEqual(client._reconnect_delay_s, 2)
        self.assertEqual(client._backoff_s, 4)
        client._on_close(None, 1000, "bye")
        self.assertEqual(client._backoff_s, 4)

        client._on_open(None)
        self.assertEqual(client._backoff_s, 2)
        for expected in (2, 4, 5, 5):
            client._scheduled = False
            client._on_close(None, 1000, "bye")
            self.assertEqual(client._reconnect_delay_s, expected)

    def test_05_run_para_com_keyboard_interrupt(self):
        client = TikFinityWS("ws://x", lambda event: None, make_config())
        with mock.patch("bridge.tikfinity_ws.websocket.WebSocketApp") as app_cls, mock.patch(
            "bridge.tikfinity_ws.time.sleep"
        ) as sleep:
            app_cls.return_value.run_forever.side_effect = KeyboardInterrupt
            client.run()
        app_cls.assert_called_once()
        sleep.assert_not_called()
        self.assertTrue(client._stop)

    def test_06_stop_publico_idempotente_fecha_app(self):
        client = TikFinityWS("ws://x", lambda event: None, make_config())
        app = mock.Mock()
        client._app = app
        client.stop()
        client.stop()
        self.assertTrue(client._stop)
        self.assertFalse(client._reconnect)
        app.close.assert_called_once()

    def test_07_stop_durante_backoff_nao_reconecta(self):
        client = TikFinityWS("ws://x", lambda event: None, make_config(reconnect_base_s=5))
        apps = [mock.Mock(name="app1"), mock.Mock(name="app2")]

        def run_forever():
            if app_cls.call_count == 1:
                client._schedule_reconnect()
                return
            raise AssertionError("nao deveria reconectar apos stop")

        with mock.patch("bridge.tikfinity_ws.websocket.WebSocketApp") as app_cls, mock.patch(
            "bridge.tikfinity_ws.time.sleep"
        ) as sleep:
            app_cls.side_effect = apps

            def sleep_side_effect(_delay):
                client.stop()

            sleep.side_effect = sleep_side_effect
            apps[0].run_forever.side_effect = run_forever
            client.run()

        app_cls.assert_called_once()
        sleep.assert_called_once_with(5)
        self.assertTrue(client._stop)
        self.assertFalse(client._reconnect)


if __name__ == "__main__":
    unittest.main()
