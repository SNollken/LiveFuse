"""Closed, safe Minecraft/RCON action catalog."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Mapping

_ALLOWED_PLACEHOLDERS = {"user", "gift", "count"}
_PLACEHOLDER_RE = re.compile(r"\{([^}]*)\}")
_SANITIZE_RE = re.compile(r"[^A-Za-z0-9_ -]+")
_ACTION_REF_RE = re.compile(r"^[A-Za-z0-9_]+$")
_FUNCTION_TEMPLATE_RE = re.compile(r"^function livefuse:[A-Za-z0-9_]+(?:/[A-Za-z0-9_]+)*$")
_SAY_TEMPLATE_RE = re.compile(r"^say [^\n\r\x00]*$")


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
        o = ord(ch)
        if o < 32 or o == 127:
            raise ActionError(f"{label} contains control character")


def _validate_template(template: str) -> None:
    if not isinstance(template, str):
        raise ActionError("template must be str")
    _reject_control_chars(template, "template")
    found = set(_PLACEHOLDER_RE.findall(template))
    unknown = found - _ALLOWED_PLACEHOLDERS
    if unknown:
        raise ActionError(f"unsupported placeholder: {sorted(unknown)!r}")
    if template.startswith("function livefuse:"):
        if not _FUNCTION_TEMPLATE_RE.fullmatch(template):
            raise ActionError("template prefix not allowed")
        return
    if template.startswith("say "):
        if not _SAY_TEMPLATE_RE.fullmatch(template):
            raise ActionError("template prefix not allowed")
        return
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

# Compat aliases: legacy preset refs -> safe catalog refs. No free command.
ACTION_ALIASES: dict[str, str] = {
    "colheita_random": "reward_random",
    "colheita_boa": "reward_good",
    "colheita_ruim": "reward_bad",
}


def resolve_action_ref(ref: str) -> str:
    return ACTION_ALIASES.get(ref, ref)


def get_action(ref: str, catalog: Mapping[str, ActionDef] | None = None) -> ActionDef:
    cat = CATALOG if catalog is None else catalog
    if not isinstance(ref, str) or not _ACTION_REF_RE.fullmatch(ref):
        raise ActionError(f"unknown action_ref: {ref!r}")
    resolved = resolve_action_ref(ref)
    try:
        action = cat[resolved]
    except KeyError as exc:
        raise ActionError(f"unknown action_ref: {ref!r}") from exc
    if not isinstance(action, ActionDef):
        raise ActionError("invalid action definition")
    if action.ref != resolved:
        raise ActionError("invalid action definition")
    _validate_template(action.template)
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
    if action.template.startswith("function livefuse:"):
        if not _FUNCTION_TEMPLATE_RE.fullmatch(command):
            raise ActionError("command prefix not allowed")
    elif action.template.startswith("say "):
        if not command.startswith("say "):
            raise ActionError("command prefix not allowed")
    else:
        raise ActionError("command prefix not allowed")
    return RenderedAction(ref=action.ref, command=command)
