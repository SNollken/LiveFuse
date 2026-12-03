import unittest

from bridge.actions import CATALOG, LiveEvent, Rule, render_action
from bridge.presets import get_preset, list_presets


class PresetsTests(unittest.TestCase):
    def test_preset_action_refs_exist_in_catalog(self):
        presets = list_presets()
        self.assertGreater(len(presets), 0)
        for preset in presets:
            ref = preset["rule"]["action_ref"]
            self.assertIn(ref, CATALOG, f"preset {preset['id']} has unknown action_ref {ref}")

    def test_all_presets_render_through_actions(self):
        event = LiveEvent(user="tester", gift="Rosa", count=7)
        for preset in list_presets():
            rendered = render_action(event, Rule(preset["rule"]["action_ref"]))
            self.assertTrue(rendered.command.startswith(("say ", "function livefuse:")))
            self.assertIn(rendered.ref, CATALOG)

    def test_colheita_presets_aligned_to_reward_refs(self):
        expected = {
            "like_colheita_random": "reward_random",
            "chat_colheita_boa": "reward_good",
            "chat_colheita_ruim": "reward_bad",
        }
        for preset_id, action_ref in expected.items():
            preset = get_preset(preset_id)
            self.assertIsNotNone(preset, preset_id)
            self.assertEqual(preset["rule"]["action_ref"], action_ref)
            rendered = render_action(LiveEvent(user="u"), Rule(preset["rule"]["action_ref"]))
            self.assertEqual(rendered.command, f"function livefuse:{action_ref}")


if __name__ == "__main__":
    unittest.main()
