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


class DefensiveValidationTests(unittest.TestCase):
    def test_invalid_like_threshold_rejected(self):
        rule = Rule(
            id="lbad",
            enabled=True,
            event="like",
            action_ref="act",
            filter=RuleFilter(like_threshold=0),
        )
        d = evaluate_event(ev("like", {"likeCount": 1, "msgId": "1", "uniqueId": "u"}), [rule], RuleState(), 1.0)
        self.assertFalse(d[0].fired)
        self.assertEqual(d[0].reason, "invalid_like_threshold")

        rule2 = Rule(
            id="lbad2",
            enabled=True,
            event="like",
            action_ref="act",
            filter=RuleFilter(like_threshold=-5),
        )
        d2 = evaluate_event(ev("like", {"likeCount": 1, "msgId": "2", "uniqueId": "u"}), [rule2], RuleState(), 1.0)
        self.assertEqual(d2[0].reason, "invalid_like_threshold")

    def test_invalid_min_count_rejected(self):
        rule = Rule(
            id="mbad",
            enabled=True,
            event="gift",
            action_ref="act",
            filter=RuleFilter(min_count=0),
        )
        d = evaluate_event(ev("gift", {"giftName": "Rose", "repeatCount": 2, "msgId": "1"}), [rule], RuleState(), 1.0)
        self.assertFalse(d[0].fired)
        self.assertEqual(d[0].reason, "invalid_min_count")

    def test_invalid_cooldown_rejected(self):
        rule = Rule(id="cdbad", enabled=True, event="follow", action_ref="act", cooldown_s=-1)
        d = evaluate_event(ev("follow", {"uniqueId": "u", "msgId": "1"}), [rule], RuleState(), 1.0)
        self.assertFalse(d[0].fired)
        self.assertEqual(d[0].reason, "invalid_cooldown_s")

        rule2 = Rule(id="cdbad2", enabled=True, event="follow", action_ref="act", cooldown_s=float("inf"))
        d2 = evaluate_event(ev("follow", {"uniqueId": "u", "msgId": "2"}), [rule2], RuleState(), 1.0)
        self.assertEqual(d2[0].reason, "invalid_cooldown_s")

    def test_invalid_chat_exact_rejected(self):
        rule = Rule(
            id="chbad",
            enabled=True,
            event="chat",
            action_ref="act",
            filter=RuleFilter(chat_exact="   "),
        )
        d = evaluate_event(ev("chat", {"comment": "hi", "msgId": "1", "uniqueId": "u"}), [rule], RuleState(), 1.0)
        self.assertFalse(d[0].fired)
        self.assertEqual(d[0].reason, "invalid_chat_exact")

        rule2 = Rule(
            id="chbad2",
            enabled=True,
            event="chat",
            action_ref="act",
            filter=RuleFilter(chat_exact="x" * 513),
        )
        d2 = evaluate_event(ev("chat", {"comment": "x", "msgId": "2", "uniqueId": "u"}), [rule2], RuleState(), 1.0)
        self.assertEqual(d2[0].reason, "invalid_chat_exact")

    def test_invalid_event_data_shape_ignored_safely(self):
        rule = Rule(id="r", enabled=True, event="follow", action_ref="act")
        bad_event = LiveEvent(event="follow", data=None, raw={})  # type: ignore[arg-type]
        d = evaluate_event(bad_event, [rule], RuleState(), 1.0)
        self.assertEqual(d, [])

    def test_invalid_rule_shape_ignored_safely(self):
        good = Rule(id="ok", enabled=True, event="follow", action_ref="act")
        d = evaluate_event(
            ev("follow", {"uniqueId": "u", "msgId": "1"}),
            [None, {"bad": True}, good],  # type: ignore[list-item]
            RuleState(),
            1.0,
        )
        self.assertEqual(len(d), 1)
        self.assertTrue(d[0].fired)
        self.assertEqual(d[0].rule_id, "ok")

    def test_gift_id_missing_mismatch(self):
        rule = Rule(
            id="gid",
            enabled=True,
            event="gift",
            action_ref="act",
            filter=RuleFilter(gift_id=123),
        )
        d = evaluate_event(ev("gift", {"giftName": "Rose", "repeatCount": 1, "msgId": "1"}), [rule], RuleState(), 1.0)
        self.assertFalse(d[0].fired)
        self.assertEqual(d[0].reason, "gift_id_mismatch")

    def test_string_numeric_filters_normalized(self):
        rule = Rule(
            id="norm",
            enabled=True,
            event="gift",
            action_ref="act",
            filter=RuleFilter(min_count="2"),  # type: ignore[arg-type]
            cooldown_s="1.5",  # type: ignore[arg-type]
        )
        state = RuleState()
        d1 = evaluate_event(ev("gift", {"giftName": "Rose", "repeatCount": 2, "msgId": "1"}), [rule], state, 10.0)
        self.assertTrue(d1[0].fired)
        d2 = evaluate_event(ev("gift", {"giftName": "Rose", "repeatCount": 2, "msgId": "2"}), [rule], state, 11.0)
        self.assertEqual(d2[0].reason, "cooldown")


class DefensiveAbuseTests(unittest.TestCase):
    def test_large_chat_payload_no_match_no_crash(self):
        rule = Rule(
            id="chat-big",
            enabled=True,
            event="chat",
            action_ref="act",
            filter=RuleFilter(chat_exact="oi"),
        )
        big = "x" * 20_000
        d = evaluate_event(ev("chat", {"comment": big, "msgId": "1", "uniqueId": "u"}), [rule], RuleState(), 1.0)
        self.assertFalse(d[0].fired)
        self.assertEqual(d[0].reason, "chat_exact_mismatch")
        self.assertIsNone(d[0].action_ref)

    def test_unicode_and_control_chars_in_chat(self):
        rule = Rule(
            id="chat-u",
            enabled=True,
            event="chat",
            action_ref="act",
            filter=RuleFilter(chat_exact="oi"),
        )
        cases = [
            ("oi\x00", "chat_exact_mismatch"),
            ("oi\x07\x1f", "chat_exact_mismatch"),
            ("oi\u200b", "chat_exact_mismatch"),
            ("  OI \n\t ", "fired"),
        ]
        for i, (comment, reason) in enumerate(cases):
            with self.subTest(comment=repr(comment)):
                d = evaluate_event(
                    ev("chat", {"comment": comment, "msgId": str(i), "uniqueId": "u"}),
                    [rule],
                    RuleState(),
                    float(i),
                )
                self.assertEqual(d[0].reason, reason)

    def test_chat_exact_rejects_oversized_and_non_string(self):
        big = "x" * 513
        rule_big = Rule(id="c1", enabled=True, event="chat", action_ref="act", filter=RuleFilter(chat_exact=big))
        d1 = evaluate_event(ev("chat", {"comment": "x", "msgId": "1", "uniqueId": "u"}), [rule_big], RuleState(), 1.0)
        self.assertEqual(d1[0].reason, "invalid_chat_exact")
        rule_bad = Rule(id="c2", enabled=True, event="chat", action_ref="act", filter=RuleFilter(chat_exact=123))  # type: ignore[arg-type]
        d2 = evaluate_event(ev("chat", {"comment": "123", "msgId": "2", "uniqueId": "u"}), [rule_bad], RuleState(), 1.0)
        self.assertEqual(d2[0].reason, "invalid_chat_exact")

    def test_extreme_numeric_filters_rejected(self):
        cases = [
            Rule(id="t1", enabled=True, event="like", action_ref="a", filter=RuleFilter(like_threshold=10**9)),
            Rule(id="t2", enabled=True, event="gift", action_ref="a", filter=RuleFilter(min_count=10**9)),
            Rule(id="t3", enabled=True, event="like", action_ref="a", filter=RuleFilter(like_threshold="99999999999999999999")),  # type: ignore[arg-type]
            Rule(id="t4", enabled=True, event="gift", action_ref="a", filter=RuleFilter(min_count=-1)),
            Rule(id="t5", enabled=True, event="like", action_ref="a", filter=RuleFilter(like_threshold=float("nan"))),  # type: ignore[arg-type]
        ]
        reasons = {
            "t1": "invalid_like_threshold",
            "t2": "invalid_min_count",
            "t3": "invalid_like_threshold",
            "t4": "invalid_min_count",
            "t5": "invalid_like_threshold",
        }
        for rule in cases:
            with self.subTest(rule_id=rule.id):
                ev_data = {"msgId": rule.id, "uniqueId": "u"}
                if rule.event == "like":
                    ev_data["likeCount"] = 1
                else:
                    ev_data["repeatCount"] = 1
                d = evaluate_event(ev(rule.event, ev_data), [rule], RuleState(), 1.0)
                self.assertFalse(d[0].fired)
                self.assertEqual(d[0].reason, reasons[rule.id])

    def test_extreme_cooldown_rejected(self):
        for cooldown_s in [float("nan"), float("inf"), -0.001, 10**9, "bad"]:
            with self.subTest(cooldown_s=cooldown_s):
                rule = Rule(id="cd", enabled=True, event="follow", action_ref="a", cooldown_s=cooldown_s)  # type: ignore[arg-type]
                d = evaluate_event(ev("follow", {"uniqueId": "u", "msgId": "1"}), [rule], RuleState(), 1.0)
                self.assertFalse(d[0].fired)
                self.assertEqual(d[0].reason, "invalid_cooldown_s")

    def test_malformed_event_shapes_ignored_safely(self):
        rule = Rule(id="r", enabled=True, event="follow", action_ref="act")
        bad_events = [
            LiveEvent(event="follow", data=[], raw={}),  # type: ignore[arg-type]
            LiveEvent(event="follow", data="x", raw={}),  # type: ignore[arg-type]
            LiveEvent(event="follow", data=123, raw={}),  # type: ignore[arg-type]
        ]
        for bad in bad_events:
            with self.subTest(data=type(bad.data).__name__):
                self.assertEqual(evaluate_event(bad, [rule], RuleState(), 1.0), [])

    def test_malformed_rule_entries_ignored(self):
        good = Rule(id="ok", enabled=True, event="follow", action_ref="act")
        rules = [None, 1, "rule", {}, good]  # type: ignore[list-item]
        d = evaluate_event(ev("follow", {"uniqueId": "u", "msgId": "m"}), rules, RuleState(), 1.0)
        self.assertEqual(len(d), 1)
        self.assertTrue(d[0].fired)
        self.assertEqual(d[0].rule_id, "ok")

    def test_large_count_values_and_negative(self):
        state = RuleState()
        rule = Rule(id="g", enabled=True, event="gift", action_ref="act", filter=RuleFilter(min_count=1))
        d_neg = evaluate_event(ev("gift", {"repeatCount": -5, "msgId": "1"}), [rule], state, 1.0)
        self.assertEqual(d_neg[0].reason, "min_count_not_met")
        d_huge = evaluate_event(ev("gift", {"repeatCount": 10**12, "msgId": "2"}), [rule], state, 2.0)
        self.assertTrue(d_huge[0].fired)
        self.assertEqual(d_huge[0].payload.get("count"), 10**12)

    def test_like_huge_delta_accumulates_without_crash(self):
        rule = Rule(id="l", enabled=True, event="like", action_ref="act", filter=RuleFilter(like_threshold=10))
        state = RuleState()
        d = evaluate_event(ev("like", {"likeCount": 10**6 + 3, "msgId": "1", "uniqueId": "u"}), [rule], state, 1.0)
        self.assertTrue(d[0].fired)
        self.assertEqual(state.like_accumulators["l"], (10**6 + 3) - 10)
        self.assertEqual(d[0].payload["like_accumulator"], (10**6 + 3) - 10)

    def test_dedupe_with_large_and_weird_values(self):
        rule = Rule(id="d", enabled=True, event="follow", action_ref="act", dedupe_key=("event", "uniqueId", "msgId"))
        state = RuleState()
        big = "u" * 5000
        e1 = ev("follow", {"uniqueId": big, "msgId": "m\x00"}, raw={"extra": {"nested": [1, 2, 3]}})
        e2 = ev("follow", {"uniqueId": big, "msgId": "m\x00"}, raw={"extra": "different"})
        d1 = evaluate_event(e1, [rule], state, 1.0)
        d2 = evaluate_event(e2, [rule], state, 2.0)
        self.assertTrue(d1[0].fired)
        self.assertEqual(d2[0].reason, "duplicate")

    def test_rule_missing_action_ref_or_event_does_not_crash(self):
        # Dataclass allows odd values; engine should not crash, just not fire.
        bad1 = Rule(id="b1", enabled=True, event="follow", action_ref="")  # empty ref not executable by actions, but engine emits decision
        d1 = evaluate_event(ev("follow", {"uniqueId": "u", "msgId": "1"}), [bad1], RuleState(), 1.0)
        self.assertEqual(len(d1), 1)
        self.assertTrue(d1[0].fired)
        self.assertEqual(d1[0].action_ref, "")

        bad2 = Rule(id="b2", enabled=True, event="", action_ref="act")
        d2 = evaluate_event(ev("follow", {"uniqueId": "u", "msgId": "2"}), [bad2], RuleState(), 1.0)
        self.assertEqual(d2, [])
