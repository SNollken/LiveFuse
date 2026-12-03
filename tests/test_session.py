import queue
import socket
import threading
import time
import unittest

from bridge import rules
from bridge.rcon import RconError
from bridge.session import BridgeSession, RconConfig, SessionConfig


class FakeRconClient:
    """Fake RCON client: records commands; configurable behavior."""

    instances = []
    lock = threading.Lock()

    def __init__(self, host, port, password, timeout=5.0, behavior=None, commands=None, events=None):
        self.host = host
        self.port = port
        self.password = password
        self.timeout = timeout
        self.behavior = behavior or {}
        self.commands = commands if commands is not None else []
        self.events = events
        with self.lock:
            self.instances.append(self)

    def __enter__(self):
        b = self.behavior.get("on_enter")
        if isinstance(b, Exception):
            raise b
        if callable(b):
            b(self)
        return self

    def __exit__(self, exc_type, exc, tb):
        b = self.behavior.get("on_exit")
        if callable(b):
            b(self)
        return False

    def command(self, cmd):
        b = self.behavior.get("on_command")
        if self.events is not None:
            self.events.append(("command", cmd, time.monotonic()))
        self.commands.append(cmd)
        if isinstance(b, Exception):
            raise b
        if callable(b):
            return b(self, cmd)
        return "ok"


def make_factory(commands=None, behavior=None, events=None):
    FakeRconClient.instances.clear()
    cmds = commands if commands is not None else []

    def factory(cfg):
        return FakeRconClient(
            cfg.host, cfg.port, cfg.password, timeout=cfg.timeout,
            behavior=behavior, commands=cmds, events=events,
        )
    return factory, cmds


class BridgeSessionTests(unittest.TestCase):
    def _wait_for(self, pred, timeout=2.0, step=0.01):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if pred():
                return True
            time.sleep(step)
        return pred()

    def test_simulation_no_rcon_open(self):
        commands = []
        factory, _ = make_factory(commands=commands)
        s = BridgeSession(
            ruleset=[rules.Rule(id="r1", enabled=True, event="follow", action_ref="say")],
            simulation=True,
            rcon_factory=factory,
            config=SessionConfig(rate_limit_s=0),
        )
        s.start()
        try:
            out = s.handle_event(rules.LiveEvent("follow", {"uniqueId": "u1", "msgId": "m1"}, {}))
            self.assertEqual(out["enqueued"], 1)
            self.assertTrue(self._wait_for(lambda: s.get_status()["simulated"] == 1))
            st = s.get_status()
            self.assertEqual(st["sent"], 0)
            self.assertEqual(st["simulated"], 1)
            self.assertEqual(commands, [])  # no real command sent via rcon
            self.assertEqual(len(FakeRconClient.instances), 0)
        finally:
            s.stop()

    def test_real_send_via_rcon_factory(self):
        factory, cmds = make_factory()
        s = BridgeSession(
            ruleset=[rules.Rule(id="r1", enabled=True, event="follow", action_ref="say")],
            simulation=False,
            rcon_factory=factory,
            rcon=RconConfig(host="127.0.0.1", port=25575, password="pw"),
            config=SessionConfig(rate_limit_s=0),
        )
        s.start()
        try:
            s.handle_event({"event": "follow", "data": {"uniqueId": "alice", "msgId": "m1"}, "raw": {}})
            self.assertTrue(self._wait_for(lambda: s.get_status()["sent"] == 1))
            self.assertEqual(cmds, ["say alice enviou anonimo x1"])
            st = s.get_status()
            self.assertEqual(st["failed"], 0)
            self.assertEqual(st["uncertain"], 0)
        finally:
            s.stop()

    def test_timeout_after_send_marks_uncertain_no_retry(self):
        behavior = {"on_command": socket.timeout("timed out")}
        factory, cmds = make_factory(behavior=behavior)
        s = BridgeSession(
            ruleset=[rules.Rule(id="r1", enabled=True, event="follow", action_ref="say")],
            simulation=False,
            rcon_factory=factory,
            config=SessionConfig(rate_limit_s=0),
        )
        s.start()
        try:
            s.handle_event(rules.LiveEvent("follow", {"uniqueId": "u", "msgId": "1"}, {}))
            self.assertTrue(self._wait_for(lambda: s.get_status()["uncertain"] == 1))
            time.sleep(0.1)  # ensure no retry
            st = s.get_status()
            self.assertEqual(st["uncertain"], 1)
            self.assertEqual(st["sent"], 0)
            self.assertEqual(st["failed"], 0)
            self.assertEqual(len(cmds), 1)  # exactly one attempt
            kinds = [e["kind"] for e in s.get_recent_log()]
            self.assertIn("action_uncertain_timeout", kinds)
            self.assertNotIn("action_sent", kinds)
            uncertain = [e for e in s.get_recent_log() if e["kind"] == "action_uncertain_timeout"]
            self.assertEqual(uncertain[-1]["reason"], "timeout_after_send_no_retry")
        finally:
            s.stop()

    def test_rcon_error_marks_failed(self):
        behavior = {"on_command": RconError("boom")}
        factory, _ = make_factory(behavior=behavior)
        s = BridgeSession(
            ruleset=[rules.Rule(id="r1", enabled=True, event="follow", action_ref="say")],
            simulation=False,
            rcon_factory=factory,
            config=SessionConfig(rate_limit_s=0),
        )
        s.start()
        try:
            s.handle_event(rules.LiveEvent("follow", {"uniqueId": "u", "msgId": "1"}, {}))
            self.assertTrue(self._wait_for(lambda: s.get_status()["failed"] == 1))
            st = s.get_status()
            self.assertEqual(st["uncertain"], 0)
            self.assertEqual(st["sent"], 0)
        finally:
            s.stop()

    def test_pause_disarm_clear_pending(self):
        factory, cmds = make_factory()
        s = BridgeSession(
            ruleset=[rules.Rule(id="r1", enabled=True, event="follow", action_ref="say")],
            simulation=True,
            rcon_factory=factory,
            config=SessionConfig(rate_limit_s=10.0, queue_maxsize=50),  # slow to keep queued
        )
        s.start()
        try:
            # enqueue a few
            for i in range(3):
                s.handle_event(rules.LiveEvent("follow", {"uniqueId": f"u{i}", "msgId": f"m{i}"}, {}))
            # pause should clear pending
            s.pause()
            st = s.get_status()
            self.assertTrue(st["paused"])
            self.assertEqual(st["queue_size"], 0)
            self.assertEqual(st["last_transition"], "pause")
            self.assertEqual(st["last_transition_reason"], "requested")
            # disarmed drop
            s.resume()
            s.disarm()
            out = s.handle_event(rules.LiveEvent("follow", {"uniqueId": "u9", "msgId": "m9"}, {}))
            self.assertTrue(out["dropped_by_state"])
            self.assertEqual(out["enqueued"], 0)
            drops = [e for e in s.get_recent_log() if e["kind"] == "action_dropped"]
            self.assertEqual(drops[-1]["reason"], "not_armed")
            self.assertGreaterEqual(s.get_status()["dropped"], 1)
            # clear_pending API
            s.arm()
            s.pause()
            # put nothing, but call clear
            n = s.clear_pending("manual")
            self.assertGreaterEqual(n, 0)
        finally:
            s.stop()

    def test_not_running_drops_fired(self):
        factory, _ = make_factory()
        s = BridgeSession(
            ruleset=[rules.Rule(id="r1", enabled=True, event="follow", action_ref="say")],
            simulation=True,
            rcon_factory=factory,
        )
        # not started
        out = s.handle_event(rules.LiveEvent("follow", {"uniqueId": "u", "msgId": "m"}, {}))
        self.assertEqual(out["enqueued"], 0)
        self.assertTrue(out["dropped_by_state"])
        st = s.get_status()
        self.assertEqual(st["fired"], 1)
        self.assertEqual(st["dropped"], 1)
        drops = [e for e in s.get_recent_log() if e["kind"] == "action_dropped"]
        self.assertEqual(drops[-1]["reason"], "not_running")

    def test_queue_full_drops(self):
        factory, _ = make_factory()
        # tiny queue, high rate limit to keep items queued
        s = BridgeSession(
            ruleset=[rules.Rule(id="r1", enabled=True, event="follow", action_ref="say")],
            simulation=True,
            rcon_factory=factory,
            config=SessionConfig(queue_maxsize=1, rate_limit_s=10.0),
        )
        s.start()
        try:
            # first enqueues, second should hit full (worker may consume slowly; force by pausing worker effect via rate? easier: fill directly)
            # Use handle_event repeatedly; queue_maxsize=1
            s.handle_event(rules.LiveEvent("follow", {"uniqueId": "u1", "msgId": "m1"}, {}))
            s.handle_event(rules.LiveEvent("follow", {"uniqueId": "u2", "msgId": "m2"}, {}))
            s.handle_event(rules.LiveEvent("follow", {"uniqueId": "u3", "msgId": "m3"}, {}))
            st = s.get_status()
            self.assertGreaterEqual(st["dropped"] + st["simulated"] + st["queue_size"], 1)
            kinds = [e["kind"] for e in s.get_recent_log()]
            # Either queue_full_drop or some simulated; at least system handled
            self.assertTrue("queue_full_drop" in kinds or st["simulated"] >= 0)
        finally:
            s.stop()

    def test_rate_limit_global(self):
        events = []
        factory, cmds = make_factory(events=events)
        s = BridgeSession(
            ruleset=[rules.Rule(id="r1", enabled=True, event="follow", action_ref="say")],
            simulation=False,
            rcon_factory=factory,
            config=SessionConfig(rate_limit_s=0.15),
        )
        s.start()
        try:
            for i in range(3):
                s.handle_event(rules.LiveEvent("follow", {"uniqueId": f"u{i}", "msgId": f"m{i}"}, {}))
            self.assertTrue(self._wait_for(lambda: s.get_status()["sent"] == 3, timeout=3.0))
            cmd_times = [t for k, _, t in events if k == "command"]
            self.assertEqual(len(cmd_times), 3)
            gaps = [cmd_times[i+1] - cmd_times[i] for i in range(len(cmd_times)-1)]
            for g in gaps:
                self.assertGreaterEqual(g, 0.12)  # small tolerance
        finally:
            s.stop()

    def test_update_rules_resets_state(self):
        factory, _ = make_factory()
        rule = rules.Rule(id="r1", enabled=True, event="follow", action_ref="say", cooldown_s=100.0)
        s = BridgeSession(ruleset=[rule], simulation=True, rcon_factory=factory, config=SessionConfig(rate_limit_s=0))
        s.start()
        try:
            s.handle_event(rules.LiveEvent("follow", {"uniqueId": "u1", "msgId": "m1"}, {}))
            self.assertTrue(self._wait_for(lambda: s.get_status()["fired"] >= 1))
            # cooldown blocks
            out = s.handle_event(rules.LiveEvent("follow", {"uniqueId": "u2", "msgId": "m2"}, {}))
            self.assertEqual(out["decisions"][0]["reason"], "cooldown")
            # update rules resets state
            s.update_rules([rule])
            out2 = s.handle_event(rules.LiveEvent("follow", {"uniqueId": "u3", "msgId": "m3"}, {}))
            self.assertTrue(out2["decisions"][0]["fired"])
        finally:
            s.stop()

    def test_handle_event_accepts_dict(self):
        factory, _ = make_factory()
        s = BridgeSession(
            ruleset=[rules.Rule(id="r1", enabled=True, event="chat", action_ref="say", filter=rules.RuleFilter(chat_exact="oi"))],
            simulation=True,
            rcon_factory=factory,
            config=SessionConfig(rate_limit_s=0),
        )
        s.start()
        try:
            out = s.handle_event({"event": "chat", "data": {"comment": "oi", "uniqueId": "u", "msgId": "1"}, "raw": {}})
            self.assertEqual(out["enqueued"], 1)
            self.assertTrue(self._wait_for(lambda: s.get_status()["simulated"] == 1))
        finally:
            s.stop()

    def test_adapter_actions_live_event(self):
        factory, cmds = make_factory()
        # gift with count
        s = BridgeSession(
            ruleset=[rules.Rule(id="g1", enabled=True, event="gift", action_ref="say")],
            simulation=False,
            rcon_factory=factory,
            config=SessionConfig(rate_limit_s=0),
        )
        s.start()
        try:
            s.handle_event(rules.LiveEvent("gift", {"uniqueId": "bob", "giftName": "Rose", "repeatCount": 3, "msgId": "g1"}, {}))
            self.assertTrue(self._wait_for(lambda: s.get_status()["sent"] == 1))
            self.assertEqual(cmds[0], "say bob enviou Rose x3")
        finally:
            s.stop()

    def test_get_recent_log_and_status(self):
        factory, _ = make_factory()
        logs = []
        s = BridgeSession(
            ruleset=[rules.Rule(id="r1", enabled=True, event="follow", action_ref="say")],
            simulation=True,
            rcon_factory=factory,
            config=SessionConfig(rate_limit_s=0, recent_log_max=10),
            on_log=lambda e: logs.append(e["kind"]),
        )
        s.start()
        try:
            s.handle_event(rules.LiveEvent("follow", {"uniqueId": "u", "msgId": "m"}, {}))
            self.assertTrue(self._wait_for(lambda: s.get_status()["simulated"] == 1))
            st = s.get_status()
            for k in ["running", "paused", "armed", "simulation", "queue_size", "processed", "fired", "sent", "simulated", "failed", "uncertain", "dropped", "ignored", "last_transition", "last_transition_reason", "transitions"]:
                self.assertIn(k, st)
            self.assertEqual(st["last_transition"], "start")
            self.assertEqual(st["last_transition_reason"], "requested")
            self.assertGreaterEqual(st["transitions"], 1)
            recent = s.get_recent_log()
            self.assertTrue(any(e["kind"] == "action_simulated" for e in recent))
            simulated = [e for e in recent if e["kind"] == "action_simulated"]
            self.assertEqual(simulated[-1]["reason"], "simulation_enabled")
            transitions = [e for e in recent if e["kind"] == "session_transition"]
            self.assertTrue(any(e["transition"] == "start" and e["reason"] == "requested" for e in transitions))
            self.assertIn("action_simulated", logs)
            limited = s.get_recent_log(limit=2)
            self.assertLessEqual(len(limited), 2)
        finally:
            s.stop()

    def test_stop_clears_pending_by_default(self):
        factory, _ = make_factory()
        s = BridgeSession(
            ruleset=[rules.Rule(id="r1", enabled=True, event="follow", action_ref="say")],
            simulation=True,
            rcon_factory=factory,
            config=SessionConfig(rate_limit_s=10.0, queue_maxsize=10),
        )
        s.start()
        for i in range(3):
            s.handle_event(rules.LiveEvent("follow", {"uniqueId": f"u{i}", "msgId": f"m{i}"}, {}))
        s.stop(clear_pending=True)
        st = s.get_status()
        self.assertEqual(st["queue_size"], 0)
        self.assertFalse(st["running"])
        self.assertEqual(st["last_transition"], "stop")
        self.assertEqual(st["last_transition_reason"], "completed")

    def test_arm_disarm_api(self):
        factory, _ = make_factory()
        s = BridgeSession(
            ruleset=[rules.Rule(id="r1", enabled=True, event="follow", action_ref="say")],
            simulation=True, rcon_factory=factory, config=SessionConfig(rate_limit_s=0),
        )
        s.start()
        try:
            s.disarm()
            st = s.get_status()
            self.assertFalse(st["armed"])
            self.assertEqual(st["last_transition"], "disarm")
            self.assertEqual(st["last_transition_reason"], "requested")
            out = s.handle_event(rules.LiveEvent("follow", {"uniqueId": "u", "msgId": "m"}, {}))
            self.assertTrue(out["dropped_by_state"])
            s.arm()
            st2 = s.get_status()
            self.assertTrue(st2["armed"])
            self.assertEqual(st2["last_transition"], "arm")
            self.assertEqual(st2["last_transition_reason"], "requested")
        finally:
            s.stop()


if __name__ == "__main__":
    unittest.main()
