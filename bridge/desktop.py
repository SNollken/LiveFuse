"""Desktop entrypoint for LiveFuse UI."""

from __future__ import annotations

import os
import sys
from typing import Any

from PyQt6.QtWidgets import QApplication

from bridge.ui.app import MainWindow
from bridge.ui.theme import APP_NAME
from bridge.app_controller import LiveFuseController


class StubController:
    """Injectable no-network controller for UI/dev smoke."""

    def __init__(self) -> None:
        self._active = False
        self._config: dict[str, Any] = {
            "ws_url": "ws://localhost:21213/",
            "rcon_host": "127.0.0.1",
            "rcon_port": 25575,
            "dry_run": True,
            "log_all": False,
        }
        self._rules: list[dict[str, Any]] = [
            {"id": "gift_say", "enabled": True, "event": "gift", "action_ref": "say", "filter": {"min_count": 1}},
        ]
        self._logs: list[dict[str, Any]] = [
            {"ts": "init", "level": "info", "message": "LiveFuse UI stub ready"},
        ]

    def get_status(self) -> dict[str, Any]:
        return {
            "ws_connected": self._active,
            "rcon_connected": self._active and not self._config["dry_run"],
            "active": self._active,
        }

    def get_config(self) -> dict[str, Any]:
        return dict(self._config)

    def update_config(self, patch: dict[str, Any]) -> dict[str, Any]:
        self._config.update({k: v for k, v in patch.items() if k in self._config})
        self._logs.append({"ts": "now", "level": "info", "message": f"config updated: {patch}"})
        return self.get_config()

    def update_connection(self, patch: dict[str, Any]) -> dict[str, Any]:
        return self.update_config(patch)

    def set_active(self, active: bool) -> None:
        self._active = bool(active)
        self._logs.append({"ts": "now", "level": "info", "message": f"session {'active' if active else 'paused'}"})

    def simulate_event(self, event: dict[str, Any]) -> None:
        self._logs.append({"ts": "now", "level": "event", "message": f"simulate {event}"})

    def list_rules(self) -> list[dict[str, Any]]:
        return [dict(r) for r in self._rules]

    def upsert_rule(self, rule: dict[str, Any]) -> None:
        rid = str(rule.get("id", "")).strip()
        if not rid:
            return
        for i, existing in enumerate(self._rules):
            if existing.get("id") == rid:
                self._rules[i] = dict(rule)
                self._logs.append({"ts": "now", "level": "info", "message": f"rule updated: {rid}"})
                return
        self._rules.append(dict(rule))
        self._logs.append({"ts": "now", "level": "info", "message": f"rule created: {rid}"})

    def disable_rule(self, rule_id: str) -> None:
        for r in self._rules:
            if r.get("id") == rule_id:
                r["enabled"] = False
                self._logs.append({"ts": "now", "level": "info", "message": f"rule disabled: {rule_id}"})
                return

    def get_logs(self) -> list[dict[str, Any]]:
        return list(self._logs)


def create_app(argv: list[str] | None = None) -> QApplication:
    argv = sys.argv if argv is None else argv
    app = QApplication.instance() or QApplication(argv)
    app.setApplicationName(APP_NAME)
    return app


def main(argv: list[str] | None = None, controller: Any | None = None) -> int:
    # Offscreen-friendly default for smoke/CI only when explicitly requested.
    if (os.environ.get("LIVEFUSE_OFFSCREEN") == "1" or os.environ.get("LIVEFORGE_OFFSCREEN") == "1") and "QT_QPA_PLATFORM" not in os.environ:
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
    app = create_app(argv)
    ctrl = controller or (StubController() if os.environ.get("LIVEFUSE_STUB") == "1" or os.environ.get("LIVEFORGE_STUB") == "1" else LiveFuseController())
    win = MainWindow(controller=ctrl, app_name=APP_NAME)
    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
