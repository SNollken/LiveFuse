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
        self.assertNotIn("rcon_password", cfg)
        self.assertNotIn("password", str(cfg).lower())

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


if __name__ == "__main__":
    unittest.main()
