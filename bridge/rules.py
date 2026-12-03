"""Pure rule engine for TikFinity/TikTok events.

No Qt, no network, no RCON. Domain-only dataclasses and evaluation.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


SUPPORTED_EVENTS = frozenset(
    {"follow", "like", "gift", "share", "chat", "subscribe", "roomUser"}
)
_DEFAULT_DEDUPE_KEY = ("event", "uniqueId", "msgId", "repeatCount")


@dataclass(frozen=True)
class LiveEvent:
    """Normalized inbound event."""

    event: str
    data: dict[str, Any]
    raw: dict[str, Any]
    ts_mono: float | None = None


@dataclass(frozen=True)
class RuleFilter:
    """Typed filter for rule matching."""

    gift_name: str | None = None
    gift_id: int | str | None = None
    min_count: int | None = None
    chat_exact: str | None = None
    like_threshold: int | None = None


@dataclass(frozen=True)
class Rule:
    """Single declarative rule."""

    id: str
    enabled: bool
    event: str
    action_ref: str
    filter: RuleFilter = field(default_factory=RuleFilter)
    cooldown_s: float = 0.0
    dedupe_key: tuple[str, ...] | None = None


@dataclass(frozen=True)
class Decision:
    """Evaluation outcome for a rule."""

    rule_id: str
    fired: bool
    reason: str
    action_ref: str | None
    payload: dict[str, Any] = field(default_factory=dict)


@dataclass
class RuleState:
    """Mutable per-session state: cooldowns, like accumulators, dedupe."""

    cooldowns: dict[str, float] = field(default_factory=dict)
    like_accumulators: dict[str, int] = field(default_factory=dict)
    dedupe_seen: dict[str, float] = field(default_factory=dict)


def _truthy(value: object) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "y", "on"}
    return bool(value)


def _is_gift_combo_in_progress(data: dict[str, Any]) -> bool:
    gift_type = data.get("giftType", data.get("gift_type"))
    is_streak = gift_type == 1 or gift_type == "1"
    repeat_end = data.get("repeatEnd", data.get("repeat_end"))
    return is_streak and not _truthy(repeat_end)


def normalize_chat_text(text: object) -> str:
    """Normalize chat for exact matching: strip/lower/collapse whitespace."""
    if text is None:
        return ""
    return " ".join(str(text).strip().lower().split())


def _coerce_int(value: object) -> int | None:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if value.is_integer():
            return int(value)
        return None
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            return int(text)
        except ValueError:
            return None
    return None


def _event_count(event: LiveEvent) -> int | None:
    data = event.data
    if event.event == "like":
        for key in ("likeCount", "like_count", "count", "delta"):
            if key in data:
                return _coerce_int(data[key])
        return None
    if event.event == "gift":
        for key in ("repeatCount", "repeat_count", "count", "diamondCount"):
            if key in data:
                return _coerce_int(data[key])
        return None
    for key in ("count", "repeatCount", "repeat_count"):
        if key in data:
            return _coerce_int(data[key])
    return None


def _dedupe_value(event: LiveEvent, field_name: str) -> object:
    if field_name == "event":
        return event.event
    if field_name in event.data:
        return event.data[field_name]
    if event.raw and field_name in event.raw:
        return event.raw[field_name]
    return None


def build_dedupe_key(event: LiveEvent, rule: Rule) -> str:
    fields = rule.dedupe_key if rule.dedupe_key else _DEFAULT_DEDUPE_KEY
    parts = [rule.id]
    for name in fields:
        parts.append(str(name))
        parts.append(repr(_dedupe_value(event, name)))
    return "|".join(parts)


def _is_duplicate(event: LiveEvent, rule: Rule, state: RuleState, now_mono: float) -> bool:
    key = build_dedupe_key(event, rule)
    seen_at = state.dedupe_seen.get(key)
    if seen_at is not None:
        # Keep entry alive for session; caller may control window externally if needed.
        # Default: any seen key is duplicate.
        state.dedupe_seen[key] = seen_at
        return True
    state.dedupe_seen[key] = now_mono
    return False


def _filter_reason(event: LiveEvent, rule: Rule) -> str | None:
    rf = rule.filter
    data = event.data

    if event.event == "gift":
        if _is_gift_combo_in_progress(data):
            return "gift_combo_in_progress"
        if rf.gift_name is not None:
            actual = data.get("giftName", data.get("gift_name"))
            if str(actual) != rf.gift_name:
                return "gift_name_mismatch"
        if rf.gift_id is not None:
            actual = data.get("giftId", data.get("gift_id"))
            if str(actual) != str(rf.gift_id):
                return "gift_id_mismatch"
        if rf.min_count is not None:
            count = _event_count(event)
            if count is None or count < rf.min_count:
                return "min_count_not_met"

    if event.event == "chat":
        if rf.chat_exact is not None:
            expected = normalize_chat_text(rf.chat_exact)
            actual = normalize_chat_text(
                data.get("comment", data.get("message", data.get("text", "")))
            )
            if actual != expected:
                return "chat_exact_mismatch"

    if event.event == "like":
        if rf.like_threshold is not None and rf.like_threshold <= 0:
            return "invalid_like_threshold"

    # Generic min_count for non-gift events if provided.
    if event.event != "gift" and rf.min_count is not None:
        count = _event_count(event)
        if count is None or count < rf.min_count:
            return "min_count_not_met"

    return None


def _cooldown_active(rule: Rule, state: RuleState, now_mono: float) -> bool:
    if rule.cooldown_s <= 0:
        return False
    last = state.cooldowns.get(rule.id)
    if last is None:
        return False
    return (now_mono - last) < rule.cooldown_s


def _fire(rule: Rule, state: RuleState, now_mono: float, payload: dict[str, Any]) -> Decision:
    if rule.cooldown_s > 0:
        state.cooldowns[rule.id] = now_mono
    return Decision(
        rule_id=rule.id,
        fired=True,
        reason="fired",
        action_ref=rule.action_ref,
        payload=payload,
    )


def _ignore(rule: Rule, reason: str, payload: dict[str, Any] | None = None) -> Decision:
    return Decision(
        rule_id=rule.id,
        fired=False,
        reason=reason,
        action_ref=None,
        payload=payload or {},
    )


def evaluate_event(
    event: LiveEvent,
    rules: list[Rule],
    state: RuleState,
    now_mono: float,
) -> list[Decision]:
    """Evaluate rules against one event. Pure, deterministic given state+now."""
    decisions: list[Decision] = []
    if event.event not in SUPPORTED_EVENTS:
        return decisions

    for rule in rules:
        if rule.event != event.event:
            continue
        if not rule.enabled:
            decisions.append(_ignore(rule, "disabled"))
            continue

        filter_reason = _filter_reason(event, rule)
        # Like threshold uses accumulator; don't reject on threshold here.
        if filter_reason is not None and not (
            event.event == "like" and filter_reason == "invalid_like_threshold"
        ):
            decisions.append(_ignore(rule, filter_reason))
            continue
        if filter_reason == "invalid_like_threshold":
            decisions.append(_ignore(rule, filter_reason))
            continue

        if _is_duplicate(event, rule, state, now_mono):
            decisions.append(_ignore(rule, "duplicate"))
            continue

        payload: dict[str, Any] = {
            "event": event.event,
            "data": dict(event.data),
        }

        if event.event == "like":
            threshold = rule.filter.like_threshold
            delta = _event_count(event)
            if delta is None or delta < 0:
                decisions.append(_ignore(rule, "invalid_like_delta", payload))
                continue
            if threshold is None:
                # No threshold: treat delta as a normal fireable event.
                if _cooldown_active(rule, state, now_mono):
                    decisions.append(_ignore(rule, "cooldown", payload))
                    continue
                payload["like_delta"] = delta
                decisions.append(_fire(rule, state, now_mono, payload))
                continue

            acc = state.like_accumulators.get(rule.id, 0) + delta
            fires = 0
            # Fire once per evaluation when crossing threshold; preserve remainder.
            if acc >= threshold:
                if _cooldown_active(rule, state, now_mono):
                    state.like_accumulators[rule.id] = acc
                    payload["like_accumulator"] = acc
                    payload["like_threshold"] = threshold
                    decisions.append(_ignore(rule, "cooldown", payload))
                    continue
                acc -= threshold
                fires = 1
            state.like_accumulators[rule.id] = acc
            payload["like_delta"] = delta
            payload["like_accumulator"] = acc
            payload["like_threshold"] = threshold
            if fires:
                decisions.append(_fire(rule, state, now_mono, payload))
            else:
                decisions.append(_ignore(rule, "like_threshold_not_reached", payload))
            continue

        if _cooldown_active(rule, state, now_mono):
            decisions.append(_ignore(rule, "cooldown", payload))
            continue

        count = _event_count(event)
        if count is not None:
            payload["count"] = count
        decisions.append(_fire(rule, state, now_mono, payload))

    return decisions
