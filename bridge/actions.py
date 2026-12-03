"""Closed, safe Minecraft/RCON action catalog."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Mapping

_ALLOWED_PLACEHOLDERS = {"user", "gift", "count"}
_PLACEHOLDER_RE = re.compile(r"\{([^}]*)\}")
_SANITIZE_RE = re.compile(r"[^A-Za-z0-9_ -]+")
_ALLOWED_PREFIXES = ("say ", "function livefuse:")


class ActionError(ValueError):
    """Invalid action definition, rule, event, or rendered command."""


@dataclass(frozen=True)
class LiveEvent:
    user: object = "anonimo"
    gift: object = "anonimo"
    count: object = "anonimo"


@dataclass(frozen=True)
class Rule:
    action_ref: str


@dataclass(frozen=True)
class ActionDef:
    ref: str
    template: str


@dataclass(frozen=True)
class RenderedAction:
    ref: str
    command: str


def sanitize_token(value: object, max_len: int = 32) -> str:
    if value is None:
        return "anonimo"
    text = _SANITIZE_RE.sub("", str(value))
    text = " ".join(text.split())[:max_len].strip()
    return text or "anonimo"


def _reject_control_chars(text: str, label: str) -> None:
    for ch in text:
        if ch in {"\n", "\r", "\x00"} or ord(ch) < 32:
            raise ActionError(f"{label} contains control character")


def _validate_template(template: str) -> None:
    _reject_control_chars(template, "template")
    found = set(_PLACEHOLDER_RE.findall(template))
    unknown = found - _ALLOWED_PLACEHOLDERS
    if unknown:
        raise ActionError(f"unsupported placeholder: {sorted(unknown)!r}")
    if not template.startswith(_ALLOWED_PREFIXES):
        raise ActionError("template prefix not allowed")


def _placeholder_value(name: str, event: LiveEvent) -> str:
    if name == "user":
        return sanitize_token(event.user)
    if name == "gift":
        return sanitize_token(event.gift)
    if name == "count":
        return sanitize_token(event.count)
    raise ActionError(f"unsupported placeholder: {name!r}")


def build_catalog() -> dict[str, ActionDef]:
    catalog = {
        "say": ActionDef("say", "say {user} enviou {gift} x{count}"),
        "spawn_zombie": ActionDef("spawn_zombie", "function livefuse:spawn_zombie"),
        "reward_random": ActionDef("reward_random", "function livefuse:reward_random"),
        "reward_good": ActionDef("reward_good", "function livefuse:reward_good"),
        "reward_bad": ActionDef("reward_bad", "function livefuse:reward_bad"),
    }
    for action in catalog.values():
        _validate_template(action.template)
    return catalog


CATALOG: dict[str, ActionDef] = build_catalog()


def get_action(ref: str, catalog: Mapping[str, ActionDef] | None = None) -> ActionDef:
    cat = CATALOG if catalog is None else catalog
    try:
        action = cat[ref]
    except KeyError as exc:
        raise ActionError(f"unknown action_ref: {ref!r}") from exc
    if not isinstance(action, ActionDef):
        raise ActionError("invalid action definition")
    return action


def render_action(
    event: LiveEvent,
    rule: Rule,
    catalog: Mapping[str, ActionDef] | None = None,
) -> RenderedAction:
    if not isinstance(event, LiveEvent):
        raise ActionError("event must be LiveEvent")
    if not isinstance(rule, Rule):
        raise ActionError("rule must be Rule")
    action = get_action(rule.action_ref, catalog)
    _validate_template(action.template)

    def _replace(match: re.Match[str]) -> str:
        name = match.group(1)
        if name not in _ALLOWED_PLACEHOLDERS:
            raise ActionError(f"unsupported placeholder: {name!r}")
        return _placeholder_value(name, event)

    command = _PLACEHOLDER_RE.sub(_replace, action.template)
    _reject_control_chars(command, "rendered command")
    if not command.startswith(_ALLOWED_PREFIXES):
        raise ActionError("command prefix not allowed")
    return RenderedAction(ref=action.ref, command=command)
