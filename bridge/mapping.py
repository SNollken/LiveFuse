"""Event-to-command mapping with strict sanitization and allowlist enforcement."""

from __future__ import annotations

import re
from typing import Any

from .config import BridgeConfig

_ALLOWED_PLACEHOLDERS = {"user", "gift", "count"}
_PLACEHOLDER_RE = re.compile(r"\{([^}]*)\}")
_SANITIZE_RE = re.compile(r"[^A-Za-z0-9_ -]+")


class UnknownEvent(Exception):
    """Event type not recognized/supported."""


class UnsafeCommand(Exception):
    """Template or rendered command violates safety rules."""


def sanitize_token(value: object, max_len: int = 32) -> str:
    if value is None:
        return "anonimo"
    text = str(value)
    text = _SANITIZE_RE.sub("", text)
    text = " ".join(text.split())
    text = text[:max_len].strip()
    return text or "anonimo"


def _truthy(value: object) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes"}
    return bool(value)


def _is_gift_combo_in_progress(data: dict[str, Any]) -> bool:
    gift_type = data.get("giftType")
    return (
        gift_type == 1 or gift_type == "1"
    ) and not _truthy(data.get("repeatEnd"))


def _validate_template(template: str) -> None:
    for ch in template:
        if ch in {"\n", "\r", "\x00"} or ord(ch) < 32:
            raise UnsafeCommand("template contains control character")
    found = set(_PLACEHOLDER_RE.findall(template))
    if not found.issubset(_ALLOWED_PLACEHOLDERS):
        raise UnsafeCommand(f"unsupported placeholder in template: {sorted(found - _ALLOWED_PLACEHOLDERS)!r}")


def _placeholder_value(name: str, data: dict[str, Any]) -> str:
    if name == "user":
        return sanitize_token(data.get("uniqueId", "anonimo"))
    if name == "gift":
        return sanitize_token(data.get("giftName", "anonimo"))
    if name == "count":
        key = "repeatCount" if "repeatCount" in data else "likeCount"
        return sanitize_token(data.get(key, "anonimo"))
    raise UnsafeCommand(f"unsupported placeholder: {name!r}")


def map_event(event: str, data: dict, config: BridgeConfig) -> str | None:
    if event not in config.allowed_events:
        return None
    template = config.command_map.get(event)
    if template is None:
        return None

    if _is_gift_combo_in_progress(data):
        return None

    _validate_template(template)

    def _replace(match: re.Match[str]) -> str:
        name = match.group(1)
        if name not in _ALLOWED_PLACEHOLDERS:
            raise UnsafeCommand(f"unsupported placeholder: {name!r}")
        return _placeholder_value(name, data)

    command = _PLACEHOLDER_RE.sub(_replace, template)

    for ch in command:
        if ch in {"\n", "\r", "\x00"} or ord(ch) < 32:
            raise UnsafeCommand("rendered command contains control character")

    if not (command.startswith("say ") or command.startswith("function livefuse:")):
        raise UnsafeCommand("command must start with 'say ' or 'function livefuse:'")

    return command
