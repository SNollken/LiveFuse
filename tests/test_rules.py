"""Tests for bridge.rules pure rule engine."""

from __future__ import annotations

import unittest

from bridge.rules import (
    Decision,
    LiveEvent,
    Rule,
    RuleFilter,
    RuleState,
    build_dedupe_key,
    evaluate_event,
    normalize_chat_text,
)


def ev(event: str, data: dict | None = None, raw: dict | None = None, ts_mono: float | None = None) -> LiveEvent:
    return LiveEvent(event=event, data=data or {}, raw=raw or {}, ts_mono=ts_mono)


class NormalizeChatTests(unittest.TestCase):
    def test_normalize_chat(self):
        self.assertEqual(normalize_chat_text("  Ola   MUNDO \n"), "ola mundo")
        self.assertEqual(normalize_chat_text(None), "")


class GiftRuleTests(unittest.TestCase):
    def test_gift_streak_ignored_until_repeat_end(self):
        rule = Rule(id="g1", enabled=True, event="gift", action_ref="act")
        state = RuleState()
        d1 = evaluate_event(
            ev("gift", {"giftName": "Rose", "giftType": 1, "repeatEnd": False, "repeatCount": 1, "msgId": "m1"}),
            [rule],
            state,
            1.0,
        )
        self.assertEqual(len(d1), 1)
        self.assertFalse(d1[0].fired)
        self.assertEqual(d1[0].reason, "gift_combo_in_progress")

        d2 = evaluate_event(
            ev("gift", {"giftName": "Rose", "giftType": 1, "repeatEnd": True, "repeatCount": 5, "msgId": "m2"}),
            [rule],
            state,
            2.0,
        )
        self.assertTrue(d2[0].fired)
        self.assertEqual(d2[0].reason, "fired")

    def test_gift_string_streak_values(self):
        rule = Rule(id="g1s", enabled=True, event="gift", action_ref="act")
        state = RuleState()
        d = evaluate_event(
            ev("gift", {"giftType": "1", "repeatEnd": "false", "msgId": "m1"}),
            [rule],
            state,
            1.0,
        )
        self.assertFalse(d[0].fired)
        self.assertEqual(d[0].reason, "gift_combo_in_progress")

    def test_gift_filter_name_id_min_count(self):
        rule = Rule(
            id="g2",
            enabled=True,
            event="gift",
            action_ref="act",
            filter=RuleFilter(gift_name="Rose", gift_id=5655, min_count=3),
        )
        state = RuleState()
        bad = evaluate_event(
            ev("gift", {"giftName": "TikTok", "giftId": 5655, "repeatCount": 3, "msgId": "a"}),
            [rule],
            state,
            1.0,
        )
        self.assertEqual(bad[0].reason, "gift_name_mismatch")
        bad2 = evaluate_event(
            ev("gift", {"giftName": "Rose", "giftId": 1, "repeatCount": 3, "msgId": "b"}),
            [rule],
            state,
            2.0,
        )
        self.assertEqual(bad2[0].reason, "gift_id_mismatch")
        bad3 = evaluate_event(
            ev("gift", {"giftName": "Rose", "giftId": 5655, "repeatCount": 2, "msgId": "c"}),
            [rule],
            state,
            3.0,
        )
        self.assertEqual(bad3[0].reason, "min_count_not_met")
        ok = evaluate_event(
            ev("gift", {"giftName": "Rose", "giftId": "5655", "repeatCount": 3, "msgId": "d"}),
            [rule],
            state,
            4.0,
        )
        self.assertTrue(ok[0].fired)


class LikeRuleTests(unittest.TestCase):
    def test_like_threshold_accumulates_and_preserves_remainder(self):
        rule = Rule(
            id="l1",
            enabled=True,
            event="like",
            action_ref="act",
            filter=RuleFilter(like_threshold=10),
        )
        state = RuleState()
        d1 = evaluate_event(ev("like", {"likeCount": 4, "msgId": "1", "uniqueId": "u"}), [rule], state, 1.0)
        self.assertFalse(d1[0].fired)
        self.assertEqual(d1[0].reason, "like_threshold_not_reached")
        self.assertEqual(state.like_accumulators["l1"], 4)

        d2 = evaluate_event(ev("like", {"likeCount": 8, "msgId": "2", "uniqueId": "u"}), [rule], state, 2.0)
        self.assertTrue(d2[0].fired)
        self.assertEqual(state.like_accumulators["l1"], 2)
        self.assertEqual(d2[0].payload["like_accumulator"], 2)

        d3 = evaluate_event(ev("like", {"likeCount": 7, "msgId": "3", "uniqueId": "u"}), [rule], state, 3.0)
        self.assertFalse(d3[0].fired)
        self.assertEqual(state.like_accumulators["l1"], 9)

    def test_like_duplicate_not_double_counted(self):
        rule = Rule(
            id="l2",
            enabled=True,
            event="like",
            action_ref="act",
            filter=RuleFilter(like_threshold=10),
        )
        state = RuleState()
        event = ev("like", {"likeCount": 6, "msgId": "same", "uniqueId": "u"})
        d1 = evaluate_event(event, [rule], state, 1.0)
        d2 = evaluate_event(event, [rule], state, 2.0)
        self.assertEqual(d1[0].reason, "like_threshold_not_reached")
        self.assertEqual(d2[0].reason, "duplicate")
        self.assertEqual(state.like_accumulators["l2"], 6)


class ChatRuleTests(unittest.TestCase):
    def test_chat_exact_normalized(self):
        rule = Rule(
            id="c1",
            enabled=True,
            event="chat",
            action_ref="act",
            filter=RuleFilter(chat_exact="  !drop   agora  "),
        )
        state = RuleState()
        ok = evaluate_event(
            ev("chat", {"comment": "!DROP agora", "msgId": "1", "uniqueId": "u"}),
            [rule],
            state,
            1.0,
        )
        self.assertTrue(ok[0].fired)
        bad = evaluate_event(
            ev("chat", {"comment": "!drop agora extra", "msgId": "2", "uniqueId": "u"}),
            [rule],
            state,
            2.0,
        )
        self.assertFalse(bad[0].fired)
        self.assertEqual(bad[0].reason, "chat_exact_mismatch")

    def test_chat_text_never_in_payload_as_command(self):
        rule = Rule(
            id="c2",
            enabled=True,
            event="chat",
            action_ref="safe_ref",
            filter=RuleFilter(chat_exact="oi"),
        )
        state = RuleState()
        d = evaluate_event(
            ev("chat", {"comment": "oi; give @a diamond", "msgId": "m", "uniqueId": "u"}),
            [rule],
            state,
            1.0,
        )
        self.assertFalse(d[0].fired)  # normalized mismatch
        # Engine never emits command text; action_ref is only on fired decisions.
        self.assertIsNone(d[0].action_ref)


class DedupeCooldownTests(unittest.TestCase):
    def test_dedupe_key_configurable(self):
        rule = Rule(
            id="d1",
            enabled=True,
            event="follow",
            action_ref="act",
            dedupe_key=("event", "uniqueId"),
        )
        state = RuleState()
        d1 = evaluate_event(ev("follow", {"uniqueId": "u1", "msgId": "a"}), [rule], state, 1.0)
        d2 = evaluate_event(ev("follow", {"uniqueId": "u1", "msgId": "b"}), [rule], state, 2.0)
        self.assertTrue(d1[0].fired)
        self.assertEqual(d2[0].reason, "duplicate")

    def test_default_dedupe_key(self):
        rule = Rule(id="d2", enabled=True, event="share", action_ref="act")
        state = RuleState()
        e1 = ev("share", {"uniqueId": "u1", "msgId": "m1", "repeatCount": 1})
        e2 = ev("share", {"uniqueId": "u1", "msgId": "m2", "repeatCount": 1})
        self.assertTrue(evaluate_event(e1, [rule], state, 1.0)[0].fired)
        self.assertTrue(evaluate_event(e2, [rule], state, 2.0)[0].fired)

    def test_cooldown_per_rule(self):
        rule = Rule(id="cd1", enabled=True, event="follow", action_ref="act", cooldown_s=10.0)
        state = RuleState()
        d1 = evaluate_event(ev("follow", {"uniqueId": "u1", "msgId": "1"}), [rule], state, 100.0)
        d2 = evaluate_event(ev("follow", {"uniqueId": "u1", "msgId": "2"}), [rule], state, 105.0)
        d3 = evaluate_event(ev("follow", {"uniqueId": "u1", "msgId": "3"}), [rule], state, 111.0)
        self.assertTrue(d1[0].fired)
        self.assertEqual(d2[0].reason, "cooldown")
        self.assertTrue(d3[0].fired)

    def test_like_cooldown_preserves_accumulator(self):
        rule = Rule(
            id="lcd",
            enabled=True,
            event="like",
            action_ref="act",
            cooldown_s=10.0,
            filter=RuleFilter(like_threshold=5),
        )
        state = RuleState()
        d1 = evaluate_event(ev("like", {"likeCount": 5, "msgId": "1", "uniqueId": "u"}), [rule], state, 1.0)
        self.assertTrue(d1[0].fired)
        d2 = evaluate_event(ev("like", {"likeCount": 5, "msgId": "2", "uniqueId": "u"}), [rule], state, 2.0)
        self.assertFalse(d2[0].fired)
        self.assertEqual(d2[0].reason, "cooldown")
        self.assertEqual(state.like_accumulators["lcd"], 5)
        d3 = evaluate_event(ev("like", {"likeCount": 1, "msgId": "3", "uniqueId": "u"}), [rule], state, 12.0)
        self.assertTrue(d3[0].fired)
        self.assertEqual(state.like_accumulators["lcd"], 1)


class GeneralRuleTests(unittest.TestCase):
    def test_disabled_rule(self):
        rule = Rule(id="off", enabled=False, event="follow", action_ref="act")
        d = evaluate_event(ev("follow", {"uniqueId": "u"}), [rule], RuleState(), 1.0)
        self.assertFalse(d[0].fired)
        self.assertEqual(d[0].reason, "disabled")

    def test_unsupported_event_returns_empty(self):
        rule = Rule(id="x", enabled=True, event="follow", action_ref="act")
        d = evaluate_event(ev("unknown", {}), [rule], RuleState(), 1.0)
        self.assertEqual(d, [])

    def test_supported_events_cover_required(self):
        required = {"follow", "like", "gift", "share", "chat", "subscribe", "roomUser"}
        for name in required:
            rule = Rule(id=name, enabled=True, event=name, action_ref="act")
            data = {"uniqueId": "u", "msgId": name}
            if name == "chat":
                data["comment"] = "hi"
                rule = Rule(id=name, enabled=True, event=name, action_ref="act", filter=RuleFilter(chat_exact="hi"))
            if name == "like":
                data["likeCount"] = 1
            d = evaluate_event(ev(name, data), [rule], RuleState(), 1.0)
            self.assertEqual(len(d), 1)
            self.assertTrue(d[0].fired, name)

    def test_decision_shape(self):
        rule = Rule(id="r", enabled=True, event="follow", action_ref="act")
        d = evaluate_event(ev("follow", {"uniqueId": "u", "msgId": "1"}), [rule], RuleState(), 1.0)[0]
        self.assertIsInstance(d, Decision)
        self.assertEqual(d.rule_id, "r")
        self.assertTrue(d.fired)
        self.assertEqual(d.action_ref, "act")
        self.assertIsInstance(d.payload, dict)

    def test_build_dedupe_key_stable(self):
        rule = Rule(id="r", enabled=True, event="follow", action_ref="a", dedupe_key=("event", "uniqueId"))
        e = ev("follow", {"uniqueId": "u1"})
        self.assertEqual(build_dedupe_key(e, rule), build_dedupe_key(e, rule))


if __name__ == "__main__":
    unittest.main()
