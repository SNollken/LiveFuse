"""Real controller wiring for LiveFuse desktop UI."""

from __future__ import annotations

import os
import socket
import threading
import time
from typing import Any

from bridge.desktop_config import default_config, load_config, save_config, validate_config
from bridge.presets import list_presets
from bridge.rcon import RconClient
from bridge.rules import Rule, RuleFilter, RuleState, evaluate_event
from bridge.session import BridgeSession, RconConfig, SessionConfig
from bridge.tikfinity_ws import TikFinityEvent, TikFinityWS


def _rule_from_dict(d: dict[str, Any]) -> Rule:
    f = d.get("filter") or {}
    rf = RuleFilter(
        min_count=f.get("min_count"),
        like_threshold=f.get("like_threshold"),
        chat_exact=f.get("chat_exact"),
        user_id=f.get("user_id"),
    )
    return Rule(
        id=str(d.get("id", "")).strip(),
        enabled=bool(d.get("enabled", True)),
        event=str(d.get("event", "gift")),
        action_ref=str(d.get("action_ref", "say")),
        filter=rf,
        cooldown_s=int(d.get("cooldown_s", 0) or 0),
    )


def _rule_to_dict(r: Rule) -> dict[str, Any]:
    f = r.filter
    filt: dict[str, Any] = {}
    if f.min_count is not None:
        filt["min_count"] = f.min_count
    if f.like_threshold is not None:
        filt["like_threshold"] = f.like_threshold
    if f.chat_exact is not None:
        filt["chat_exact"] = f.chat_exact
    if f.user_id is not None:
        filt["user_id"] = f.user_id
    return {
        "id": r.id,
        "enabled": r.enabled,
        "event": r.event,
        "action_ref": r.action_ref,
        "filter": filt,
        "cooldown_s": r.cooldown_s,
    }


class LiveFuseController:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._config = load_config()
        self._rules: list[Rule] = [_rule_from_dict(r) for r in self._config.get("action_rules", [])]
        self._logs: list[dict[str, Any]] = []
        self._ws_connected = False
        self._ws_stop = threading.Event()
        self._ws_thread: threading.Thread | None = None
        self._active = False
        self._state = RuleState()
        self._session = self._build_session()
        self._log("info", "LiveFuse controller pronto")
        if bool(self._config.get("arm_on_start", False)):
            self._session.arm()

    # --- UI contract ---

    def get_status(self) -> dict[str, Any]:
        st = self._session.get_status()
        return {
            "ws_connected": self._ws_connected,
            "rcon_connected": None if bool(self._config.get("dry_run", True)) else st.get("running"),
            "active": bool(st.get("running") and not st.get("paused")),
            "armed": bool(st.get("armed", True)),
            "simulation": bool(self._config.get("dry_run", True)),
            "metrics": {
                "processed": st.get("processed", 0),
                "fired": st.get("fired", 0),
                "sent": st.get("sent", 0),
                "simulated": st.get("simulated", 0),
                "failed": st.get("failed", 0),
                "uncertain": st.get("uncertain", 0),
                "dropped": st.get("dropped", 0),
                "ignored": st.get("ignored", 0),
                "queue_size": st.get("queue_size", 0),
            },
        }

    def get_config(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._config)

    def update_config(self, patch: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            next_cfg = dict(self._config)
            for k, v in patch.items():
                if k in next_cfg and k != "action_rules":
                    next_cfg[k] = v
            next_cfg = validate_config(next_cfg)
            save_config(next_cfg, None)
            self._config = next_cfg
            self._rebuild_session_locked()
        self._log("info", f"config atualizada: {sorted(patch.keys())}")
        return self.get_config()

    def update_connection(self, patch: dict[str, Any]) -> dict[str, Any]:
        return self.update_config(patch)

    def set_active(self, active: bool) -> None:
        active = bool(active)
        with self._lock:
            self._active = active
        if active:
            self._session.start()
            if bool(self._config.get("arm_on_start", False)):
                self._session.arm()
            self._start_ws()
            self._log("info", "sessão ativada")
        else:
            self._stop_ws()
            self._session.pause()
            self._session.clear_pending("session_paused")
            self._log("info", "sessão pausada; pendências limpas")

    def set_armed(self, armed: bool) -> None:
        if armed:
            self._session.arm()
            self._log("info", "sessão armada")
        else:
            self._session.disarm()
            self._session.clear_pending("disarmed")
            self._log("info", "sessão desarmada; pendências limpas")

    def simulate_event(self, event: dict[str, Any]) -> None:
        self._session.handle_event(event)
        self._log("event", f"simulação: {event.get('event')}")

    def list_rules(self) -> list[dict[str, Any]]:
        with self._lock:
            return [_rule_to_dict(r) for r in self._rules]

    def upsert_rule(self, rule: dict[str, Any]) -> None:
        nr = _rule_from_dict(rule)
        if not nr.id:
            raise ValueError("rule.id obrigatório")
        with self._lock:
            replaced = False
            out = []
            for r in self._rules:
                if r.id == nr.id:
                    out.append(nr)
                    replaced = True
                else:
                    out.append(r)
            if not replaced:
                out.append(nr)
            self._rules = out
            self._config["action_rules"] = [_rule_to_dict(r) for r in self._rules]
            save_config(self._config, None)
            self._session.update_rules(self._rules)
        self._log("info", f"regra salva: {nr.id}")

    def disable_rule(self, rule_id: str) -> None:
        with self._lock:
            changed = False
            for r in self._rules:
                if r.id == rule_id and r.enabled:
                    r.enabled = False
                    changed = True
            if changed:
                self._config["action_rules"] = [_rule_to_dict(r) for r in self._rules]
                save_config(self._config, None)
                self._session.update_rules(self._rules)
        self._log("info", f"regra desativada: {rule_id}")

    def get_logs(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._logs)

    def clear_logs(self) -> None:
        with self._lock:
            self._logs.clear()

    def list_presets(self) -> list[dict[str, Any]]:
        return list_presets()

    def test_ws(self) -> tuple[bool, str]:
        url = str(self._config.get("ws_url", "ws://127.0.0.1:21213/"))
        try:
            u = url.replace("ws://", "").replace("wss://", "")
            host = u.split("/")[0].split(":")[0]
            port = int(u.split("/")[0].split(":")[1]) if ":" in u.split("/")[0] else 80
            with socket.create_connection((host, port), timeout=1.5):
                return True, f"WS alcançável: {host}:{port}"
        except Exception as exc:
            return False, f"WS indisponível: {exc}"

    def test_rcon(self) -> tuple[bool, str]:
        if bool(self._config.get("dry_run", True)):
            return True, "Dry-run ativo: sem conexão RCON (simulação)."
        pwd = os.environ.get(str(self._config.get("rcon_password_env", "RCON_PASSWORD")), "")
        if not pwd:
            return False, "Senha RCON ausente no env."
        host = str(self._config.get("rcon_host", "127.0.0.1"))
        port = int(self._config.get("rcon_port", 25575))
        try:
            with RconClient(host, port, pwd, timeout=3.0) as c:
                resp = c.command("list")
            return True, f"RCON ok: {resp[:120]}"
        except Exception as exc:
            return False, f"RCON falhou: {exc}"

    # --- internals ---

    def _log(self, level: str, message: str) -> None:
        row = {"ts": time.strftime("%H:%M:%S"), "level": level, "message": message}
        with self._lock:
            self._logs.append(row)
            if len(self._logs) > 1000:
                self._logs = self._logs[-1000:]

    def _build_session(self) -> BridgeSession:
        cfg = self._config
        sim = bool(cfg.get("dry_run", True))
        rcon = RconConfig(
            host=str(cfg.get("rcon_host", "127.0.0.1")),
            port=int(cfg.get("rcon_port", 25575)),
            password=os.environ.get(str(cfg.get("rcon_password_env", "RCON_PASSWORD")), ""),
            timeout=5.0,
        )
        sess = BridgeSession(
            ruleset=list(self._rules),
            simulation=sim,
            rcon=rcon,
            config=SessionConfig(queue_maxsize=200, recent_log_max=500),
            on_log=lambda e: self._log(str(e.get("kind", "info")), str(e.get("message") or e)),
        )
        return sess

    def _rebuild_session_locked(self) -> None:
        was_active = self._active
        try:
            self._stop_ws()
            self._session.stop(clear_pending=True)
        except Exception:
            pass
        self._session = self._build_session()
        self._session.update_rules(self._rules)
        if was_active:
            self._session.start()
            self._start_ws()

    def _start_ws(self) -> None:
        if bool(self._config.get("dry_run", True)):
            self._log("info", "dry-run ativo: WS TikFinity não necessário para simulação")
            return
        with self._lock:
            if self._ws_thread and self._ws_thread.is_alive():
                return
            self._ws_stop.clear()
            url = str(self._config.get("ws_url", "ws://127.0.0.1:21213/"))
            self._ws_thread = threading.Thread(target=self._ws_loop, args=(url,), daemon=True, name="livefuse-ws")
            self._ws_thread.start()

    def _stop_ws(self) -> None:
        self._ws_stop.set()
        with self._lock:
            self._ws_connected = False

    def _ws_loop(self, url: str) -> None:
        self._log("info", f"WS conectando: {url}")
        while not self._ws_stop.is_set():
            ws = TikFinityWS(url, self._on_ws_event, self._ws_config_adapter())
            try:
                mon = threading.Thread(target=self._monitor_ws_stop, args=(ws,), daemon=True)
                mon.start()
                ws.run()
            except Exception as exc:
                self._log("warn", f"WS erro: {exc}")
            with self._lock:
                self._ws_connected = False
            if self._ws_stop.wait(timeout=1.0):
                break

    def _monitor_ws_stop(self, ws: TikFinityWS) -> None:
        while not self._ws_stop.is_set():
            time.sleep(0.2)
        try:
            ws._stop = True
        except Exception:
            pass

    def _ws_config_adapter(self):
        from types import SimpleNamespace

        return SimpleNamespace(
            log_all=bool(self._config.get("log_all", False)),
            reconnect_base_s=1.0,
            reconnect_max_s=30.0,
        )

    def _on_ws_event(self, evt: TikFinityEvent) -> None:
        with self._lock:
            self._ws_connected = True
        self._session.handle_event({"event": evt.event, "data": evt.data, "raw": evt.raw})
        self._log("event", f"ws {evt.event}")
