import os
import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import bridge.app_controller as app_controller
from bridge.app_controller import LiveFuseController


class FakeWS:
    instances = []

    def __init__(self, url, on_event, config):
        self.url = url
        self.on_event = on_event
        self.config = config
        self._stop = False
        self.run_calls = 0
        self.stop_calls = 0
        self._run_evt = threading.Event()
        self._block_evt = threading.Event()
        FakeWS.instances.append(self)

    def run(self):
        self.run_calls += 1
        self._run_evt.set()
        while not self._stop and not self._block_evt.wait(timeout=0.05):
            pass

    def stop(self):
        self.stop_calls += 1
        self._stop = True
        self._block_evt.set()


class FakeWSNoStopAttr:
    instances = []

    def __init__(self, url, on_event, config):
        self.url = url
        self.on_event = on_event
        self.config = config
        self._stop = False
        self.run_calls = 0
        self._run_evt = threading.Event()
        self._block_evt = threading.Event()
        FakeWSNoStopAttr.instances.append(self)

    def run(self):
        self.run_calls += 1
        self._run_evt.set()
        while not self._stop and not self._block_evt.wait(timeout=0.05):
            pass


class AppControllerTests(unittest.TestCase):
    def setUp(self):
        FakeWS.instances.clear()
        FakeWSNoStopAttr.instances.clear()
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg_path = os.path.join(self.tmp.name, "config.json")
        self._patchers = []

        p = mock.patch.object(app_controller, "load_config", return_value=app_controller.default_config())
        self._patchers.append(p)
        p.start()
        p2 = mock.patch.object(app_controller, "save_config", side_effect=lambda cfg, path=None: self.cfg_path)
        self._patchers.append(p2)
        p2.start()
        p3 = mock.patch.object(app_controller, "validate_config", side_effect=lambda c: dict(c))
        self._patchers.append(p3)
        p3.start()
        p4 = mock.patch.object(app_controller, "TikFinityWS", FakeWS)
        self._patchers.append(p4)
        p4.start()

    def tearDown(self):
        for p in reversed(self._patchers):
            p.stop()
        self.tmp.cleanup()

    def _wait(self, pred, timeout=2.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if pred():
                return True
            time.sleep(0.02)
        return pred()

    def test_status_defaults_coherent(self):
        c = LiveFuseController()
        st = c.get_status()
        self.assertFalse(st["active"])
        self.assertTrue(st["armed"])
        self.assertTrue(st["simulation"])
        self.assertFalse(st["ws_connected"])
        self.assertIsNone(st["rcon_connected"])
        self.assertEqual(st["ws_state"], "disabled")
        self.assertEqual(st["rcon_state"], "simulated")
        self.assertEqual(st["state"], "stopped")
        for k in ["processed", "fired", "sent", "simulated", "failed", "uncertain", "dropped", "ignored", "queue_size"]:
            self.assertIsInstance(st["metrics"][k], int)
        c.set_active(False)

    def test_set_active_simulation_no_ws_thread(self):
        c = LiveFuseController()
        c.set_active(True)
        st = c.get_status()
        self.assertTrue(st["active"])
        self.assertTrue(st["simulation"])
        self.assertFalse(st["ws_connected"])
        self.assertEqual(FakeWS.instances, [])
        logs = c.get_logs()
        self.assertTrue(any("dry-run" in l["message"].lower() or "simulação" in l["message"].lower() for l in logs))
        c.set_active(False)
        st2 = c.get_status()
        self.assertFalse(st2["active"])
        self.assertFalse(st2["ws_connected"])

    def test_ws_lifecycle_non_dry_run(self):
        cfg = app_controller.default_config()
        cfg["dry_run"] = False
        cfg["ws_url"] = "ws://127.0.0.1:21213/"
        app_controller.load_config.return_value = cfg
        c = LiveFuseController()
        c.set_active(True)
        self.assertTrue(self._wait(lambda: len(FakeWS.instances) == 1))
        ws = FakeWS.instances[0]
        self.assertTrue(self._wait(lambda: ws.run_calls == 1))
        from types import SimpleNamespace

        ws.on_event(SimpleNamespace(event="chat", data={"comment": "oi"}, raw={}))
        self.assertTrue(self._wait(lambda: c.get_status()["ws_connected"] is True))
        st = c.get_status()
        self.assertTrue(st["active"])
        self.assertEqual(st["rcon_connected"], True)
        self.assertEqual(st["ws_state"], "connected")
        self.assertEqual(st["rcon_state"], "connected")
        self.assertEqual(st["state"], "running")
        c.set_active(False)
        self.assertTrue(self._wait(lambda: c.get_status()["ws_connected"] is False))
        self.assertTrue(self._wait(lambda: ws.stop_calls >= 1))
        st2 = c.get_status()
        self.assertFalse(st2["active"])
        self.assertEqual(st2["rcon_connected"], False)
        self.assertEqual(st2["rcon_state"], "disconnected")

    def test_ws_stop_compat_no_public_stop(self):
        self._patchers[-1].stop()
        self._patchers.pop()
        p = mock.patch.object(app_controller, "TikFinityWS", FakeWSNoStopAttr)
        self._patchers.append(p)
        p.start()

        cfg = app_controller.default_config()
        cfg["dry_run"] = False
        app_controller.load_config.return_value = cfg
        c = LiveFuseController()
        c.set_active(True)
        self.assertTrue(self._wait(lambda: len(FakeWSNoStopAttr.instances) == 1))
        ws = FakeWSNoStopAttr.instances[0]
        self.assertTrue(self._wait(lambda: ws.run_calls == 1))
        c.set_active(False)
        self.assertTrue(self._wait(lambda: ws._stop is True))
        self.assertFalse(c.get_status()["ws_connected"])

    def test_test_ws_parsing_and_errors(self):
        c = LiveFuseController()
        c._config["ws_url"] = "ws:///bad"
        ok, msg = c.test_ws()
        self.assertFalse(ok)
        self.assertIn("WS TCP indisponível", msg)

        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        port = srv.getsockname()[1]
        try:
            c._config["ws_url"] = f"ws://127.0.0.1:{port}/"
            ok, msg = c.test_ws()
            self.assertTrue(ok)
            self.assertIn(str(port), msg)
            self.assertIn("handshake WS não validado", msg)
        finally:
            srv.close()

    def test_get_status_metrics_ints_and_ws_flag(self):
        c = LiveFuseController()
        st = c.get_status()
        self.assertIs(st["ws_connected"], False)
        self.assertIs(st["simulation"], True)
        self.assertIs(st["active"], False)
        with c._lock:
            c._ws_connected = True
        self.assertFalse(c.get_status()["ws_connected"])

    def test_on_ws_event_ignored_when_stopped(self):
        cfg = app_controller.default_config()
        cfg["dry_run"] = False
        app_controller.load_config.return_value = cfg
        c = LiveFuseController()
        c.set_active(True)
        self.assertTrue(self._wait(lambda: len(FakeWS.instances) == 1))
        ws = FakeWS.instances[0]
        c.set_active(False)
        self.assertTrue(self._wait(lambda: not c.get_status()["ws_connected"]))
        from types import SimpleNamespace

        ws.on_event(SimpleNamespace(event="chat", data={}, raw={}))
        time.sleep(0.05)
        self.assertFalse(c.get_status()["ws_connected"])


    def test_export_logs_sanitizes_by_default_and_respects_log_all(self):
        c = LiveFuseController()
        c._config["log_all"] = False
        with c._lock:
            c._logs.append({"ts": "00:00:01", "level": "info", "message": "m", "password": "secret", "command": "say hi"})
        c._session._emit("action_enqueued", rule_id="r1", command="say hi", payload={"k": "v"}, raw={"token": "x"})
        out = os.path.join(self.tmp.name, "logs_default.json")
        path = c.export_logs(out)
        self.assertTrue(os.path.exists(path))
        import json

        data = json.loads(Path(path).read_text(encoding="utf-8"))
        self.assertFalse(data["log_all"])
        mlogs = [e for e in data["controller_logs"] if e.get("message") == "m"]
        self.assertTrue(mlogs)
        self.assertEqual(mlogs[-1]["password"], "[REDACTED]")
        self.assertEqual(mlogs[-1]["command"], "[OMITTED]")
        session = data["session_logs"]
        enq = [e for e in session if e.get("kind") == "action_enqueued"]
        self.assertTrue(enq)
        self.assertEqual(enq[-1]["command"], "[OMITTED]")
        self.assertEqual(enq[-1]["payload"], "[OMITTED]")
        self.assertEqual(enq[-1]["raw"], "[OMITTED]")

        c._config["log_all"] = True
        out2 = os.path.join(self.tmp.name, "logs_all.json")
        path2 = c.export_logs(out2)
        data2 = json.loads(Path(path2).read_text(encoding="utf-8"))
        self.assertTrue(data2["log_all"])
        enq2 = [e for e in data2["session_logs"] if e.get("kind") == "action_enqueued"]
        self.assertEqual(enq2[-1]["command"], "say hi")
        self.assertEqual(enq2[-1]["payload"], {"k": "v"})
        self.assertEqual(enq2[-1]["raw"], {"token": "[REDACTED]"})

    def test_get_recent_log_sanitized(self):
        c = LiveFuseController()
        c._config["log_all"] = False
        c._session._emit("action_enqueued", rule_id="r1", command="say hi", payload={"k": "v"}, raw={"secret": "s"})
        recent = c.get_recent_log(limit=10)
        enq = [e for e in recent if e.get("kind") == "action_enqueued"]
        self.assertTrue(enq)
        self.assertEqual(enq[-1]["command"], "[OMITTED]")
        self.assertEqual(enq[-1]["payload"], "[OMITTED]")
        self.assertEqual(enq[-1]["raw"], "[OMITTED]")


if __name__ == "__main__":
    unittest.main()

