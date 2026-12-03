import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from bridge.desktop_config import (
    DesktopConfigError,
    default_config,
    get_config_path,
    load_config,
    save_config,
    validate_config,
)


class DesktopConfigTests(unittest.TestCase):
    def test_default_config_has_no_secrets(self):
        cfg = default_config()
        self.assertEqual(cfg["schema_version"], 1)
        for secret_key in ("rcon_password", "password", "secret", "token", "api_key"):
            self.assertNotIn(secret_key, cfg)
        # env-name field allowed; must not store actual secret value
        self.assertEqual(cfg["rcon_password_env"], "RCON_PASSWORD")

    def test_get_config_path_uses_localappdata(self):
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": r"C:\Users\sofia\AppData\Local"}, clear=False):
            path = get_config_path()
        self.assertEqual(path, Path(r"C:\Users\sofia\AppData\Local\LiveFuse\config.json"))

    def test_save_and_load_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "config.json"
            cfg = default_config()
            cfg["dry_run"] = False
            cfg["allowed_events"] = ["gift"]
            saved = save_config(cfg, path)
            self.assertEqual(saved, path)
            loaded = load_config(path)
            self.assertEqual(loaded["dry_run"], False)
            self.assertEqual(loaded["allowed_events"], ["gift"])
            self.assertEqual(loaded["schema_version"], 1)

    def test_atomic_save_preserves_previous_on_invalid(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "config.json"
            good = default_config()
            good["log_all"] = True
            save_config(good, path)
            before = path.read_text(encoding="utf-8")
            bad = default_config()
            bad["rcon_password"] = "secret"
            with self.assertRaises(DesktopConfigError):
                save_config(bad, path)
            self.assertEqual(path.read_text(encoding="utf-8"), before)
            self.assertTrue(load_config(path)["log_all"])

    def test_load_invalid_json_raises_and_preserves_file(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "config.json"
            path.write_text("{broken", encoding="utf-8")
            with self.assertRaises(DesktopConfigError):
                load_config(path)
            self.assertEqual(path.read_text(encoding="utf-8"), "{broken")

    def test_secret_keys_rejected(self):
        cfg = default_config()
        cfg["rcon_password"] = "nope"
        with self.assertRaises(DesktopConfigError):
            validate_config(cfg)

    def test_validation_rejects_bad_values(self):
        base = default_config()
        cases = [
            {"ws_url": "ws://evil.example/"},
            {"ws_url": "ws://localhost.evil.com/"},
            {"ws_url": "ws://127.0.0.1.evil/"},
            {"rcon_host": "10.0.0.1"},
            {"rcon_port": 70000},
            {"dry_run": "yes"},
            {"allowed_events": []},
            {"action_rules": [{"action_ref": ""}]},
        ]
        for patch in cases:
            cfg = default_config()
            cfg.update(patch)
            with self.subTest(patch=patch):
                with self.assertRaises(DesktopConfigError):
                    validate_config(cfg)

    def test_missing_file_returns_default(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "missing.json"
            self.assertEqual(load_config(path), default_config())

    def test_migration_adds_defaults(self):
        cfg = validate_config({"schema_version": 1, "dry_run": False})
        self.assertEqual(cfg["schema_version"], 1)
        self.assertFalse(cfg["dry_run"])
        self.assertEqual(cfg["ws_url"], default_config()["ws_url"])
        self.assertFalse(cfg["arm_on_start"])
        self.assertEqual(cfg["rcon_password_env"], "RCON_PASSWORD")

    def test_new_fields_persist_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "config.json"
            cfg = default_config()
            cfg["arm_on_start"] = True
            cfg["rcon_password_env"] = "MY_RCON_ENV"
            save_config(cfg, path)
            loaded = load_config(path)
            self.assertTrue(loaded["arm_on_start"])
            self.assertEqual(loaded["rcon_password_env"], "MY_RCON_ENV")

    def test_new_fields_validation(self):
        bad_arm = default_config()
        bad_arm["arm_on_start"] = "yes"
        with self.assertRaises(DesktopConfigError):
            validate_config(bad_arm)

        for bad_env in ["", "  ", 123, "bad-name", "1BAD", "has space", "RCON;DROP"]:
            cfg = default_config()
            cfg["rcon_password_env"] = bad_env
            with self.subTest(bad_env=bad_env):
                with self.assertRaises(DesktopConfigError):
                    validate_config(cfg)

    def test_migration_old_config_keeps_safe_defaults(self):
        old = {"schema_version": 1, "ws_url": "ws://localhost:21213/", "rcon_host": "127.0.0.1", "rcon_port": 25575}
        cfg = validate_config(old)
        self.assertFalse(cfg["arm_on_start"])
        self.assertEqual(cfg["rcon_password_env"], "RCON_PASSWORD")
        self.assertEqual(cfg["schema_version"], 1)

    def test_rcon_password_env_name_not_secret_value(self):
        cfg = default_config()
        cfg["rcon_password_env"] = "RCON_PASSWORD"
        validated = validate_config(cfg)
        self.assertEqual(validated["rcon_password_env"], "RCON_PASSWORD")
        # actual secret key still rejected
        bad = default_config()
        bad["rcon_password"] = "secret"
        with self.assertRaises(DesktopConfigError):
            validate_config(bad)


if __name__ == "__main__":
    unittest.main()
