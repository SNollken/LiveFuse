"""Load and validate TOML configuration for the RCON bridge."""

import math
import os
import tomllib
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

_RCON_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
_WS_HOSTS = frozenset({"localhost", "127.0.0.1"})


@dataclass(frozen=True)
class BridgeConfig:
    ws_url: str
    rcon_host: str
    rcon_port: int
    rcon_password: str = field(repr=False)
    allowed_events: frozenset[str]
    command_map: dict[str, str]
    dry_run: bool
    dedupe_window_s: float
    reconnect_base_s: float
    reconnect_max_s: float
    log_all: bool


def _section(data: dict[str, Any], name: str) -> dict[str, Any]:
    section = data.get(name)
    if not isinstance(section, dict):
        raise ValueError(f"missing or invalid [{name}] section")
    return section


def _need(section: dict[str, Any], key: str, section_name: str) -> Any:
    if key not in section:
        raise ValueError(f"missing required key: [{section_name}].{key}")
    return section[key]


def _string(section: dict[str, Any], key: str, section_name: str) -> str:
    value = _need(section, key, section_name)
    if not isinstance(value, str) or not value:
        raise ValueError(f"invalid [{section_name}].{key}: non-empty string required")
    return value


def _number(section: dict[str, Any], key: str, section_name: str) -> float:
    value = _need(section, key, section_name)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"invalid [{section_name}].{key}: number required")
    try:
        number = float(value)
    except OverflowError as exc:
        raise ValueError(f"invalid [{section_name}].{key}: number out of range") from exc
    if not math.isfinite(number) or number <= 0:
        raise ValueError(
            f"invalid [{section_name}].{key}: finite number > 0 required"
        )
    return number


def load_config(path: str) -> BridgeConfig:
    """Read *path* as TOML and return a validated :class:`BridgeConfig`."""
    with open(path, "rb") as handle:
        data = tomllib.load(handle)

    bridge = _section(data, "bridge")
    events = _section(data, "events")
    commands = _section(data, "commands")

    ws_url = _string(bridge, "ws_url", "bridge")
    if not (
        ws_url.startswith("ws://localhost") or ws_url.startswith("ws://127.0.0.1")
    ):
        raise ValueError("invalid [bridge].ws_url: only local ws:// URLs are allowed")
    try:
        ws_host = urlsplit(ws_url).hostname
    except ValueError as exc:
        raise ValueError("invalid [bridge].ws_url: malformed URL") from exc
    if ws_host not in _WS_HOSTS:
        raise ValueError("invalid [bridge].ws_url: only local ws:// URLs are allowed")

    rcon_host = _string(bridge, "rcon_host", "bridge")
    if rcon_host not in _RCON_HOSTS:
        raise ValueError("invalid [bridge].rcon_host: only loopback hosts are allowed")

    rcon_port = _need(bridge, "rcon_port", "bridge")
    if type(rcon_port) is not int or not 1 <= rcon_port <= 65535:
        raise ValueError("invalid [bridge].rcon_port: integer in 1-65535 required")

    env_name = _string(bridge, "rcon_password_env", "bridge")
    try:
        rcon_password = os.environ[env_name]
    except KeyError as exc:
        raise ValueError(
            f"missing RCON password environment variable: {env_name}"
        ) from exc

    dry_run = _need(bridge, "dry_run", "bridge")
    if type(dry_run) is not bool:
        raise ValueError("invalid [bridge].dry_run: boolean required")

    dedupe_window_s = _number(bridge, "dedupe_window_s", "bridge")
    reconnect_base_s = _number(bridge, "reconnect_base_s", "bridge")
    reconnect_max_s = _number(bridge, "reconnect_max_s", "bridge")
    if reconnect_max_s < reconnect_base_s:
        raise ValueError(
            "invalid [bridge].reconnect_max_s: must be >= [bridge].reconnect_base_s"
        )

    log_all = _need(bridge, "log_all", "bridge")
    if type(log_all) is not bool:
        raise ValueError("invalid [bridge].log_all: boolean required")

    allowed = _need(events, "allowed", "events")
    if not isinstance(allowed, list) or not allowed:
        raise ValueError("invalid [events].allowed: non-empty list required")
    if any(not isinstance(name, str) or not name for name in allowed):
        raise ValueError("invalid [events].allowed: names must be non-empty strings")
    allowed_events = frozenset(allowed)

    if not isinstance(commands, dict) or not commands:
        raise ValueError("invalid [commands]: non-empty event -> template map required")
    if any(
        not isinstance(name, str)
        or not name
        or not isinstance(template, str)
        or not template
        for name, template in commands.items()
    ):
        raise ValueError("invalid [commands]: names and templates must be non-empty strings")

    return BridgeConfig(
        ws_url=ws_url,
        rcon_host=rcon_host,
        rcon_port=rcon_port,
        rcon_password=rcon_password,
        allowed_events=allowed_events,
        command_map=dict(commands),
        dry_run=dry_run,
        dedupe_window_s=dedupe_window_s,
        reconnect_base_s=reconnect_base_s,
        reconnect_max_s=reconnect_max_s,
        log_all=log_all,
    )
