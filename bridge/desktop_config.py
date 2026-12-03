"""Versioned desktop config persistence in %LOCALAPPDATA%/LiveFuse/config.json."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

SCHEMA_VERSION = 1
APP_DIR_NAME = "LiveFuse"
LEGACY_APP_DIR_NAME = "TikLiveBridge"
CONFIG_NAME = "config.json"
_FORBIDDEN_KEYS = {"rcon_password", "password", "secret", "token", "api_key"}

DEFAULT_CONFIG: dict[str, Any] = {
    "schema_version": SCHEMA_VERSION,
    "ws_url": "ws://localhost:21213/",
    "rcon_host": "127.0.0.1",
    "rcon_port": 25575,
    "dry_run": True,
    "log_all": False,
    "arm_on_start": False,
    "rcon_password_env": "RCON_PASSWORD",
    "allowed_events": ["chat", "gift", "share", "follow", "like", "roomUser", "subscribe"],
    "action_rules": [],
}


class DesktopConfigError(ValueError):
    """Invalid desktop config."""


def get_config_path() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        base = str(Path.home() / "AppData" / "Local")
    return Path(base) / APP_DIR_NAME / CONFIG_NAME


def default_config() -> dict[str, Any]:
    return json.loads(json.dumps(DEFAULT_CONFIG))


def _reject_secrets(data: Any, path: str = "$") -> None:
    if isinstance(data, dict):
        for key, value in data.items():
            key_s = str(key)
            if key_s.lower() in _FORBIDDEN_KEYS:
                raise DesktopConfigError(f"secret key not allowed: {path}.{key_s}")
            _reject_secrets(value, f"{path}.{key_s}")
    elif isinstance(data, list):
        for i, item in enumerate(data):
            _reject_secrets(item, f"{path}[{i}]")


def migrate_config(data: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise DesktopConfigError("config must be object")
    version = data.get("schema_version", 1)
    if version != SCHEMA_VERSION:
        raise DesktopConfigError(f"unsupported schema_version: {version!r}")
    merged = default_config()
    for key in DEFAULT_CONFIG:
        if key in data:
            merged[key] = data[key]
    merged["schema_version"] = SCHEMA_VERSION
    return merged


def validate_config(data: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise DesktopConfigError("config must be object")
    _reject_secrets(data)
    cfg = migrate_config(data)

    ws_url = cfg.get("ws_url")
    if not isinstance(ws_url, str):
        raise DesktopConfigError("invalid ws_url")
    try:
        parsed = urlparse(ws_url)
    except Exception:
        raise DesktopConfigError("invalid ws_url")
    if parsed.scheme != "ws" or parsed.hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise DesktopConfigError("invalid ws_url")

    host = cfg.get("rcon_host")
    if host not in {"127.0.0.1", "localhost", "::1"}:
        raise DesktopConfigError("invalid rcon_host")

    port = cfg.get("rcon_port")
    if type(port) is not int or not 1 <= port <= 65535:
        raise DesktopConfigError("invalid rcon_port")

    for key in ("dry_run", "log_all", "arm_on_start"):
        if type(cfg.get(key)) is not bool:
            raise DesktopConfigError(f"invalid {key}")

    env_name = cfg.get("rcon_password_env")
    if not isinstance(env_name, str) or not env_name.strip():
        raise DesktopConfigError("invalid rcon_password_env")
    env_name = env_name.strip()
    if not all(c.isalnum() or c == "_" for c in env_name) or env_name[0].isdigit():
        raise DesktopConfigError("invalid rcon_password_env")
    cfg["rcon_password_env"] = env_name

    allowed = cfg.get("allowed_events")
    if not isinstance(allowed, list) or not allowed or any(
        not isinstance(x, str) or not x for x in allowed
    ):
        raise DesktopConfigError("invalid allowed_events")
    cfg["allowed_events"] = list(allowed)

    rules = cfg.get("action_rules")
    if not isinstance(rules, list):
        raise DesktopConfigError("invalid action_rules")
    clean_rules = []
    for i, rule in enumerate(rules):
        if not isinstance(rule, dict):
            raise DesktopConfigError(f"invalid action_rules[{i}]")
        _reject_secrets(rule, f"$.action_rules[{i}]")
        ref = rule.get("action_ref")
        if not isinstance(ref, str) or not ref:
            raise DesktopConfigError(f"invalid action_rules[{i}].action_ref")
        clean = {"action_ref": ref}
        if "id" in rule:
            if not isinstance(rule["id"], str) or not rule["id"].strip():
                raise DesktopConfigError(f"invalid action_rules[{i}].id")
            clean["id"] = rule["id"].strip()
        if "enabled" in rule:
            if type(rule["enabled"]) is not bool:
                raise DesktopConfigError(f"invalid action_rules[{i}].enabled")
            clean["enabled"] = rule["enabled"]
        if "event" in rule:
            if not isinstance(rule["event"], str) or not rule["event"].strip():
                raise DesktopConfigError(f"invalid action_rules[{i}].event")
            clean["event"] = rule["event"].strip()
        if "cooldown_s" in rule:
            cd = rule["cooldown_s"]
            if isinstance(cd, bool) or not isinstance(cd, (int, float)) or float(cd) < 0:
                raise DesktopConfigError(f"invalid action_rules[{i}].cooldown_s")
            clean["cooldown_s"] = float(cd)
        if "filter" in rule:
            f = rule["filter"]
            if not isinstance(f, dict):
                raise DesktopConfigError(f"invalid action_rules[{i}].filter")
            cf = {}
            for k in ("gift_name", "gift_id", "min_count", "chat_exact", "like_threshold"):
                if k in f and f[k] is not None:
                    cf[k] = f[k]
            clean["filter"] = cf
        clean_rules.append(clean)
    cfg["action_rules"] = clean_rules

    return cfg


def get_legacy_config_path() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        base = str(Path.home() / "AppData" / "Local")
    return Path(base) / LEGACY_APP_DIR_NAME / CONFIG_NAME


def load_config(path: str | Path | None = None) -> dict[str, Any]:
    cfg_path = Path(path) if path is not None else get_config_path()
    legacy_path = get_legacy_config_path() if path is None else None
    source = cfg_path
    if not cfg_path.exists():
        if legacy_path is not None and legacy_path.exists():
            source = legacy_path
        else:
            return default_config()
    try:
        raw = json.loads(source.read_text(encoding="utf-8"))
    except Exception as exc:
        raise DesktopConfigError(f"failed to read config: {exc}") from exc
    cfg = validate_config(raw)
    if source != cfg_path and path is None:
        try:
            save_config(cfg, cfg_path)
        except Exception:
            pass
    return cfg


def save_config(data: dict[str, Any], path: str | Path | None = None) -> Path:
    cfg_path = Path(path) if path is not None else get_config_path()
    cfg = validate_config(data)
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = cfg_path.with_name(f".{cfg_path.name}.{os.getpid()}.tmp")
    payload = json.dumps(cfg, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    try:
        with tmp_path.open("w", encoding="utf-8", newline="\n") as fh:
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, cfg_path)
    finally:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except OSError:
            pass
    return cfg_path
