"""Allowlist, rejection and sanitization checks for bridge.mapping."""

import unittest

from bridge.config import BridgeConfig
from bridge.mapping import UnsafeCommand, map_event, sanitize_token


def make_config(**overrides):
    values = dict(
        ws_url="ws://localhost:21213/",
        rcon_host="127.0.0.1",
        rcon_port=25575,
        rcon_password="x",
        allowed_events=frozenset({"gift", "like", "follow"}),
        command_map={
            "gift": "say {user} enviou {gift} x{count}",
            "like": "say {user} curtiu {count}",
            "follow": "say {user} seguiu",
        },
        dry_run=True,
        dedupe_window_s=2.0,
        reconnect_base_s=1.0,
        reconnect_max_s=30.0,
        log_all=False,
    )
    values.update(overrides)
    return BridgeConfig(**values)


class MappingTests(unittest.TestCase):
    def test_gift_normal(self):
        command = map_event(
            "gift",
            {"uniqueId": "TestUser", "giftName": "Rosa", "repeatCount": 3},
            make_config(),
        )
        self.assertEqual(command, "say TestUser enviou Rosa x3")

    def test_event_outside_allowlist(self):
        self.assertIsNone(map_event("chat", {"uniqueId": "TestUser"}, make_config()))

    def test_gift_combo_in_progress(self):
        config = make_config()
        for gift_type in (1, "1"):
            with self.subTest(gift_type=gift_type):
                self.assertIsNone(
                    map_event(
                        "gift",
                        {
                            "uniqueId": "TestUser",
                            "giftName": "Rosa",
                            "repeatCount": 3,
                            "giftType": gift_type,
                        },
                        config,
                    )
                )

    def test_malicious_unique_id_is_sanitized(self):
        config = make_config()
        for payload in ("; kill @a", '" /give @a diamond 64'):
            with self.subTest(payload=payload):
                command = map_event(
                    "gift",
                    {
                        "uniqueId": payload,
                        "giftName": "Rosa",
                        "repeatCount": 3,
                    },
                    config,
                )
                self.assertTrue(command.startswith("say "), command)
                for forbidden in (";", "@a", "/"):
                    self.assertNotIn(forbidden, command)

    def test_unsafe_template_rejected(self):
        config = make_config(command_map={"gift": "function evil:run {comment}"})
        with self.assertRaises(UnsafeCommand):
            map_event(
                "gift",
                {"uniqueId": "TestUser", "giftName": "Rosa", "repeatCount": 3},
                config,
            )

    def test_sanitize_token_defaults_and_length(self):
        self.assertEqual(sanitize_token(None), "anonimo")
        self.assertLessEqual(len(sanitize_token("a" * 100)), 32)


if __name__ == "__main__":
    unittest.main()
