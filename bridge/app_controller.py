"""Real controller wiring for LiveFuse desktop UI."""

from __future__ import annotations

import json
import os
import socket
import threading
import time
from pathlib import Path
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
        simulation = bool(self._config.get("dry_run", True))
        running = bool(st.get("running"))
        paused = bool(st.get("paused"))
        with self._lock:
            ws_connected = bool(self._ws_connected) and not simulation
            active = bool(self._active) and running and not paused
            ws_thread_alive = bool(self._ws_thread and self._ws_thread.is_alive())

        ws_state = "disabled" if simulation else ("connected" if ws_connected else ("degraded" if (active and not ws_thread_alive) else "disconnected"))
        if simulation:
            rcon_state = "simulated"
            rcon_connected: bool | None = None
        else:
            rcon_connected = running and not paused
            rcon_state = "connected" if rcon_connected else "disconnected"

        return {
            "ws_connected": ws_connected,
            "ws_state": ws_state,
            "rcon_connected": rcon_connected,
            "rcon_state": rcon_state,
            "active": active,
            "armed": bool(st.get("armed", True)),
            "simulation": simulation,
            "state": "simulated" if simulation and active else ("running" if active else ("paused" if paused else "stopped")),
            "metrics": {
                "processed": int(st.get("processed", 0) or 0),
                "fired": int(st.get("fired", 0) or 0),
                "sent": int(st.get("sent", 0) or 0),
                "simulated": int(st.get("simulated", 0) or 0),
                "failed": int(st.get("failed", 0) or 0),
                "uncertain": int(st.get("uncertain", 0) or 0),
                "dropped": int(st.get("dropped", 0) or 0),
                "ignored": int(st.get("ignored", 0) or 0),
                "queue_size": int(st.get("queue_size", 0) or 0),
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

    def _sanitize_log_value(self, value: Any, *, include_payload: bool) -> Any:
        secret_keys = {
            "password", "rcon_password", "secret", "token", "api_key",
            "authorization", "cookie", "set-cookie",
        }
        if isinstance(value, dict):
            out: dict[str, Any] = {}
            for k, v in value.items():
                ks = str(k)
                kl = ks.lower()
                if kl in secret_keys or any(s in kl for s in ("password", "secret", "token", "api_key")):
                    out[ks] = "[REDACTED]"
                    continue
                if not include_payload and kl in {"raw", "payload", "data", "command"}:
                    out[ks] = "[OMITTED]"
                    continue
                out[ks] = self._sanitize_log_value(v, include_payload=include_payload)
            return out
        if isinstance(value, list):
            return [self._sanitize_log_value(v, include_payload=include_payload) for v in value]
        if isinstance(value, tuple):
            return [self._sanitize_log_value(v, include_payload=include_payload) for v in value]
        if isinstance(value, (str, int, float, bool)) or value is None:
            return value
        return str(value)

    def _sanitize_log_entry(self, entry: dict[str, Any], *, include_payload: bool) -> dict[str, Any]:
        return self._sanitize_log_value(dict(entry), include_payload=include_payload)

    def export_logs(self, path: str | os.PathLike[str]) -> str:
        """Export sanitized logs to local JSON file. Returns absolute path."""
        target = Path(path).expanduser()
        if not str(target):
            raise ValueError("path obrigatório")
        with self._lock:
            cfg = dict(self._config)
            controller_logs = list(self._logs)
        include_payload = bool(cfg.get("log_all", False))
        session_logs = []
        get_recent = getattr(self._session, "get_recent_log", None)
        if callable(get_recent):
            try:
                session_logs = list(get_recent() or [])
            except Exception as exc:
                session_logs = [{"ts": time.strftime("%H:%M:%S"), "level": "warn", "message": f"falha ao ler session log: {exc}"}]
        payload = {
            "exported_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "log_all": include_payload,
            "controller_logs": [self._sanitize_log_entry(e, include_payload=include_payload) for e in controller_logs if isinstance(e, dict)],
            "session_logs": [self._sanitize_log_entry(e, include_payload=include_payload) for e in session_logs if isinstance(e, dict)],
        }
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(f".{target.name}.{os.getpid()}.tmp")
        text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
        try:
            with tmp.open("w", encoding="utf-8", newline="\n") as fh:
                fh.write(text)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, target)
        finally:
            try:
                if tmp.exists():
                    tmp.unlink()
            except OSError:
                pass
        self._log("info", f"logs exportados: {target}")
        return str(target.resolve())

    def get_logs(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._logs)

    def clear_logs(self) -> None:
        with self._lock:
            self._logs.clear()

    def get_recent_log(self, limit: int | None = None) -> list[dict[str, Any]]:
        get_recent = getattr(self._session, "get_recent_log", None)
        if not callable(get_recent):
            return []
        try:
            items = list(get_recent(limit) or [])
        except TypeError:
            items = list(get_recent() or [])
            if limit is not None:
                items = items[-max(0, int(limit)) :]
        include_payload = bool(self._config.get("log_all", False))
        return [self._sanitize_log_entry(e, include_payload=include_payload) for e in items if isinstance(e, dict)]


    def list_presets(self) -> list[dict[str, Any]]:
        return list_presets()

    def test_ws(self) -> tuple[bool, str]:
        url = str(self._config.get("ws_url", "ws://127.0.0.1:21213/"))
        try:
            u = url.replace("ws://", "").replace("wss://", "")
            hostport = u.split("/")[0]
            host = hostport.split(":")[0]
            if not host:
                return False, "WS TCP indisponível: host vazio"
            if ":" in hostport:
                port = int(hostport.split(":")[1])
            else:
                port = 443 if url.startswith("wss://") else 80
            with socket.create_connection((host, port), timeout=1.5):
                return True, f"WS TCP alcançável (handshake WS não validado): {host}:{port}"
        except Exception as exc:
            return False, f"WS TCP indisponível: {exc}"

    def test_rcon(self) -> tuple[bool, str]:
        if bool(self._config.get("dry_run", True)):
            return True, "Dry-run ativo: RCON simulado (sem conexão real)."
        pwd = os.environ.get(str(self._config.get("rcon_password_env", "RCON_PASSWORD")), "")
        if not pwd:
            return False, "RCON não testado: senha ausente no env."
        host = str(self._config.get("rcon_host", "127.0.0.1"))
        port = int(self._config.get("rcon_port", 25575))
        try:
            with RconClient(host, port, pwd, timeout=3.0) as c:
                resp = c.command("list")
            return True, f"RCON conectado: {resp[:120]}"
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
        except Exception as exc:
            self._log("warn", f"erro ao parar sessão para rebuild: {exc}")
        self._session = self._build_session()
        self._session.update_rules(self._rules)
        self._ws_connected = False
        if was_active:
            self._session.start()
            self._start_ws()

    def _start_ws(self) -> None:
        if bool(self._config.get("dry_run", True)):
            with self._lock:
                self._ws_connected = False
            self._log("info", "dry-run ativo: WS TikFinity não necessário para simulação")
            return
        with self._lock:
            if self._ws_thread and self._ws_thread.is_alive():
                return
            self._ws_stop.clear()
            self._ws_connected = False
            url = str(self._config.get("ws_url", "ws://127.0.0.1:21213/"))
            self._ws_thread = threading.Thread(target=self._ws_loop, args=(url,), daemon=True, name="livefuse-ws")
            self._ws_thread.start()

    def _stop_ws(self) -> None:
        self._ws_stop.set()
        with self._lock:
            self._ws_connected = False
            if not (self._ws_thread and self._ws_thread.is_alive()):
                self._ws_thread = None

    def _ws_loop(self, url: str) -> None:
        self._log("info", f"WS conectando: {url}")
        while not self._ws_stop.is_set():
            ws = TikFinityWS(url, self._on_ws_event, self._ws_config_adapter())
            mon = threading.Thread(target=self._monitor_ws_stop, args=(ws,), daemon=True)
            mon.start()
            try:
                ws.run()
            except Exception as exc:
                if not self._ws_stop.is_set():
                    self._log("warn", f"WS erro: {exc}")
            finally:
                with self._lock:
                    self._ws_connected = False
            if self._ws_stop.wait(timeout=1.0):
                break
        self._log("info", "WS loop encerrado")

    def _monitor_ws_stop(self, ws: TikFinityWS) -> None:
        while not self._ws_stop.is_set():
            time.sleep(0.2)
        stop = getattr(ws, "stop", None)
        if callable(stop):
            try:
                stop()
            except Exception:
                pass
        else:
            try:
                ws._stop = True  # ponytail: compat até TikFinityWS expor stop() público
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
        if self._ws_stop.is_set():
            return
        with self._lock:
            if not self._ws_connected:
                self._ws_connected = True
                self._log("info", "WS conectado")
        self._session.handle_event({"event": evt.event, "data": evt.data, "raw": evt.raw})
        self._log("event", f"ws {evt.event}")
