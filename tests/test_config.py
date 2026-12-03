"""Config load/validation/rejection tests for bridge.config."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from bridge.config import BridgeConfig, load_config


def _base_toml(**overrides):
    data = {
        "ws_url": "ws://127.0.0.1:21213/",
        "rcon_host": "127.0.0.1",
        "rcon_port": 25575,
        "rcon_password_env": "RCON_PASSWORD",
        "dry_run": True,
        "dedupe_window_s": 2.0,
        "reconnect_base_s": 1.0,
        "reconnect_max_s": 30.0,
        "log_all": False,
        "allowed": ["chat", "gift"],
        "commands": {"chat": "say hi"},
    }
    data.update(overrides)
    allowed = ", ".join(f'"{x}"' for x in data["allowed"])
    commands = "\n".join(
        f'{k} = "{v}"' for k, v in data["commands"].items()
    )
    return f"""[bridge]
ws_url = "{data['ws_url']}"
rcon_host = "{data['rcon_host']}"
rcon_port = {data['rcon_port']}
rcon_password_env = "{data['rcon_password_env']}"
dry_run = {str(data['dry_run']).lower()}
dedupe_window_s = {data['dedupe_window_s']}
reconnect_base_s = {data['reconnect_base_s']}
reconnect_max_s = {data['reconnect_max_s']}
log_all = {str(data['log_all']).lower()}

[events]
allowed = [{allowed}]

[commands]
{commands}
"""


def _load(text, env=None):
    env = {"RCON_PASSWORD": "secret"} if env is None else env
    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "config.toml"
        path.write_text(text, encoding="utf-8")
        with mock.patch.dict(os.environ, env, clear=True):
            return load_config(str(path))


class ConfigLoadTests(unittest.TestCase):
    def test_valid_load(self):
        cfg = _load(_base_toml())
        self.assertIsInstance(cfg, BridgeConfig)
        self.assertEqual(cfg.ws_url, "ws://127.0.0.1:21213/")
        self.assertEqual(cfg.rcon_host, "127.0.0.1")
        self.assertEqual(cfg.rcon_port, 25575)
        self.assertEqual(cfg.rcon_password, "secret")
        self.assertEqual(cfg.allowed_events, frozenset({"chat", "gift"}))
        self.assertEqual(cfg.command_map, {"chat": "say hi"})
        self.assertIs(cfg.dry_run, True)
        self.assertEqual(cfg.dedupe_window_s, 2.0)
        self.assertEqual(cfg.reconnect_base_s, 1.0)
        self.assertEqual(cfg.reconnect_max_s, 30.0)
        self.assertIs(cfg.log_all, False)

    def test_ws_url_localhost_parsed(self):
        cfg = _load(_base_toml(ws_url="ws://localhost:21213/"))
        self.assertEqual(cfg.ws_url, "ws://localhost:21213/")

    def test_rcon_password_env_missing(self):
        with self.assertRaisesRegex(ValueError, "missing RCON password environment variable: RCON_PASSWORD"):
            _load(_base_toml(), env={})


class ConfigRejectionTests(unittest.TestCase):
    def assert_invalid(self, text, msg, env=None):
        with self.assertRaisesRegex(ValueError, msg):
            _load(text, env=env)

    def test_ws_url_non_local_rejected(self):
        self.assert_invalid(_base_toml(ws_url="ws://example.com:21213/"), r"invalid \[bridge\]\.ws_url")

    def test_ws_url_malformed_rejected(self):
        # urlsplit accepts many odd strings; contract requires clear rejection
        self.assert_invalid(_base_toml(ws_url="ws://:21213/"), r"invalid \[bridge\]\.ws_url")

    def test_ws_url_non_ws_scheme_rejected(self):
        self.assert_invalid(_base_toml(ws_url="http://127.0.0.1:21213/"), r"invalid \[bridge\]\.ws_url")

    def test_rcon_host_non_loopback_rejected(self):
        self.assert_invalid(_base_toml(rcon_host="0.0.0.0"), r"invalid \[bridge\]\.rcon_host")

    def test_rcon_port_out_of_range_rejected(self):
        bad = _base_toml().replace("rcon_port = 25575", "rcon_port = 70000")
        self.assert_invalid(bad, r"invalid \[bridge\]\.rcon_port")

    def test_dry_run_bool_required(self):
        bad = _base_toml().replace("dry_run = true", 'dry_run = "true"')
        self.assert_invalid(bad, r"invalid \[bridge\]\.dry_run: boolean required")

    def test_log_all_bool_required(self):
        bad = _base_toml().replace("log_all = false", "log_all = 0")
        self.assert_invalid(bad, r"invalid \[bridge\]\.log_all: boolean required")

    def test_dedupe_window_must_be_positive(self):
        bad = _base_toml().replace("dedupe_window_s = 2.0", "dedupe_window_s = 0")
        self.assert_invalid(bad, r"invalid \[bridge\]\.dedupe_window_s")

    def test_reconnect_base_must_be_positive(self):
        bad = _base_toml().replace("reconnect_base_s = 1.0", "reconnect_base_s = -1")
        self.assert_invalid(bad, r"invalid \[bridge\]\.reconnect_base_s")

    def test_reconnect_max_must_be_gte_base(self):
        bad = _base_toml().replace("reconnect_max_s = 30.0", "reconnect_max_s = 0.5")
        self.assert_invalid(bad, r"invalid \[bridge\]\.reconnect_max_s: must be >= \[bridge\]\.reconnect_base_s")

    def test_allowed_events_non_empty(self):
        bad = _base_toml().replace('allowed = ["chat", "gift"]', "allowed = []")
        self.assert_invalid(bad, r"invalid \[events\]\.allowed: non-empty list required")

    def test_allowed_events_strings_only(self):
        bad = _base_toml().replace('allowed = ["chat", "gift"]', 'allowed = ["chat", ""]')
        self.assert_invalid(bad, r"invalid \[events\]\.allowed: names must be non-empty strings")

    def test_commands_non_empty(self):
        bad = """[bridge]
ws_url = "ws://127.0.0.1:21213/"
rcon_host = "127.0.0.1"
rcon_port = 25575
rcon_password_env = "RCON_PASSWORD"
dry_run = true
dedupe_window_s = 2.0
reconnect_base_s = 1.0
reconnect_max_s = 30.0
log_all = false

[events]
allowed = ["chat"]

[commands]
"""
        self.assert_invalid(bad, r"invalid \[commands\]: non-empty event -> template map required")

    def test_command_templates_non_empty_strings(self):
        bad = _base_toml().replace('chat = "say hi"', 'chat = ""')
        self.assert_invalid(bad, r"invalid \[commands\]: names and templates must be non-empty strings")

    def test_missing_section_rejected(self):
        bad = """[bridge]
ws_url = "ws://127.0.0.1:21213/"
rcon_host = "127.0.0.1"
rcon_port = 25575
rcon_password_env = "RCON_PASSWORD"
dry_run = true
dedupe_window_s = 2.0
reconnect_base_s = 1.0
reconnect_max_s = 30.0
log_all = false

[events]
allowed = ["chat"]
"""
        self.assert_invalid(bad, r"missing or invalid \[commands\] section")


if __name__ == "__main__":
    unittest.main()
