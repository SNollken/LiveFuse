import unittest

from bridge.actions import (
    CATALOG,
    ActionError,
    LiveEvent,
    Rule,
    get_action,
    render_action,
    sanitize_token,
)


class ActionsTests(unittest.TestCase):
    def test_catalog_has_required_actions(self):
        for ref in ("say", "spawn_zombie", "reward_random", "reward_good", "reward_bad"):
            self.assertIn(ref, CATALOG)

    def test_render_say_sanitizes_tokens(self):
        rendered = render_action(
            LiveEvent(user=";kill @a", gift="Rosa\n\r", count="2\x001"),
            Rule("say"),
        )
        self.assertEqual(rendered.command, "say kill a enviou Rosa x21")
        self.assertNotIn(";", rendered.command)
        self.assertNotIn("@", rendered.command)

    def test_render_function_action(self):
        rendered = render_action(LiveEvent(user="u"), Rule("reward_good"))
        self.assertEqual(rendered.command, "function livefuse:reward_good")

    def test_unknown_action_ref_rejected(self):
        with self.assertRaises(ActionError):
            render_action(LiveEvent(), Rule("free_command"))

    def test_unknown_placeholder_rejected(self):
        bad_catalog = dict(CATALOG)
        from bridge.actions import ActionDef

        bad_catalog["bad"] = ActionDef("bad", "say {user} {comment}")
        with self.assertRaises(ActionError):
            render_action(LiveEvent(user="x"), Rule("bad"), bad_catalog)

    def test_prefix_rejected(self):
        from bridge.actions import ActionDef

        bad_catalog = {"bad": ActionDef("bad", "give {user} diamond 1")}
        with self.assertRaises(ActionError):
            render_action(LiveEvent(user="x"), Rule("bad"), bad_catalog)

    def test_control_chars_rejected(self):
        from bridge.actions import ActionDef

        bad_catalog = {"bad": ActionDef("bad", "say hi\nthere")}
        with self.assertRaises(ActionError):
            render_action(LiveEvent(), Rule("bad"), bad_catalog)

    def test_sanitize_token_default_and_limit(self):
        self.assertEqual(sanitize_token(None), "anonimo")
        self.assertEqual(sanitize_token("!@#"), "anonimo")
        self.assertLessEqual(len(sanitize_token("a" * 100)), 32)

    def test_get_action_unknown(self):
        with self.assertRaises(ActionError):
            get_action("nope")


if __name__ == "__main__":
    unittest.main()
