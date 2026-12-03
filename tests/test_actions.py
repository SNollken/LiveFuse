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

    def test_legacy_colheita_aliases_resolve_safely(self):
        cases = {
            "colheita_random": ("reward_random", "function livefuse:reward_random"),
            "colheita_boa": ("reward_good", "function livefuse:reward_good"),
            "colheita_ruim": ("reward_bad", "function livefuse:reward_bad"),
        }
        for ref, (resolved, command) in cases.items():
            rendered = render_action(LiveEvent(user="u", gift="g", count=1), Rule(ref))
            self.assertEqual(rendered.ref, resolved)
            self.assertEqual(rendered.command, command)

    def test_large_payload_sanitized_and_bounded(self):
        big = "A" * 10_000
        rendered = render_action(
            LiveEvent(user=big, gift=big + "\n\r\t\x00\x07", count="9" * 10_000),
            Rule("say"),
        )
        self.assertTrue(rendered.command.startswith("say "))
        self.assertLessEqual(len(rendered.command), len("say  enviou  x") + 32 * 3)
        self.assertNotIn("\n", rendered.command)
        self.assertNotIn("\r", rendered.command)
        self.assertNotIn("\x00", rendered.command)

    def test_unicode_and_control_chars_sanitized(self):
        rendered = render_action(
            LiveEvent(user=" usuário🔥\u200b\t", gift="🎁\x1f", count="1\x7f"),
            Rule("say"),
        )
        self.assertEqual(rendered.ref, "say")
        self.assertRegex(rendered.command, r"^say [A-Za-z0-9_ -]* enviou [A-Za-z0-9_ -]* x[A-Za-z0-9_ -]*$")
        self.assertNotIn("\x7f", rendered.command)
        self.assertNotIn("\x1f", rendered.command)

    def test_malformed_placeholders_rejected(self):
        from bridge.actions import ActionDef

        cases = [
            "say { user }",
            "say {USER}",
            "say {}",
            "say {user!r}",
            "say {user:>10}",
            "say {0}",
            "say {user.__class__}",
        ]
        for template in cases:
            with self.subTest(template=template):
                with self.assertRaises(ActionError):
                    render_action(LiveEvent(user="x"), Rule("bad"), {"bad": ActionDef("bad", template)})

    def test_function_template_injection_rejected(self):
        from bridge.actions import ActionDef

        bad_templates = [
            "function livefuse:../evil",
            "function livefuse:ok;give @a diamond",
            "function livefuse:ok\nsay hi",
            "function livefuse:{user}",
            "function livefuse:ok | whoami",
        ]
        for template in bad_templates:
            with self.subTest(template=template):
                with self.assertRaises(ActionError):
                    render_action(LiveEvent(user="x"), Rule("bad"), {"bad": ActionDef("bad", template)})

    def test_ref_and_template_type_validation(self):
        from bridge.actions import ActionDef

        for bad_ref in [None, 123, "", "reward_random;drop", "../x", "say hi", "colheita boa"]:
            with self.subTest(bad_ref=bad_ref):
                with self.assertRaises(ActionError):
                    get_action(bad_ref)  # type: ignore[arg-type]

        with self.assertRaises(ActionError):
            render_action(LiveEvent(), Rule("bad"), {"bad": ActionDef("bad", 123)})  # type: ignore[arg-type]

    def test_render_rejects_control_chars_even_if_template_somehow_bypassed(self):
        from bridge.actions import ActionDef

        # Template validator rejects controls, but keep render path defensive.
        with self.assertRaises(ActionError):
            render_action(LiveEvent(user="a"), Rule("bad"), {"bad": ActionDef("bad", "say hi\x7fthere {user}")})

    def test_catalog_allowlist_invariants(self):
        for ref, action in CATALOG.items():
            self.assertRegex(ref, r"^[A-Za-z0-9_]+$")
            self.assertTrue(
                action.template.startswith("say ") or action.template.startswith("function livefuse:"),
                ref,
            )
            rendered = render_action(LiveEvent(user="u", gift="g", count=1), Rule(ref))
            self.assertTrue(
                rendered.command.startswith("say ") or rendered.command.startswith("function livefuse:"),
                rendered.command,
            )
            self.assertNotRegex(rendered.command, r"[;\n\r\x00\x7f]")


if __name__ == "__main__":
    unittest.main()
