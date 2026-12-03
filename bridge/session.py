"""MVP bridge session: evaluate rules, render safe actions, execute via RCON worker."""

from __future__ import annotations

import logging
import queue
import socket
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Callable

from . import actions
from . import rules
from .rcon import RconClient, RconError

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RconConfig:
    host: str = "127.0.0.1"
    port: int = 25575
    password: str = field(default="", repr=False)
    timeout: float = 5.0


@dataclass(frozen=True)
class SessionConfig:
    queue_maxsize: int = 100
    rate_limit_s: float = 1.0
    recent_log_max: int = 200


@dataclass
class SessionStatus:
    running: bool = False
    paused: bool = False
    armed: bool = True
    simulation: bool = True
    queue_size: int = 0
    processed: int = 0
    fired: int = 0
    sent: int = 0
    simulated: int = 0
    failed: int = 0
    uncertain: int = 0
    dropped: int = 0
    ignored: int = 0
    last_transition: str = ""
    last_transition_reason: str = ""


class BridgeSession:
    """MVP executor session. No Qt, no WS. Thread-safe public API."""

    def __init__(
        self,
        *,
        ruleset: list[rules.Rule] | None = None,
        rcon: RconConfig | None = None,
        config: SessionConfig | None = None,
        simulation: bool = True,
        armed: bool = True,
        on_log: Callable[[dict[str, Any]], None] | None = None,
        now_mono: Callable[[], float] | None = None,
        sleep: Callable[[float], None] | None = None,
        rcon_factory: Callable[[RconConfig], Any] | None = None,
    ) -> None:
        self._lock = threading.RLock()
        self._rules: list[rules.Rule] = list(ruleset or [])
        self._rcon = rcon or RconConfig()
        self._config = config or SessionConfig()
        self._simulation = bool(simulation)
        self._armed = bool(armed)
        self._paused = False
        self._running = False
        self._stop_event = threading.Event()
        self._wake_event = threading.Event()
        self._worker: threading.Thread | None = None
        self._queue: queue.Queue[dict[str, Any] | None] = queue.Queue(
            maxsize=max(1, int(self._config.queue_maxsize))
        )
        self._state = rules.RuleState()
        self._status = SessionStatus(armed=self._armed, simulation=self._simulation)
        self._recent_log: deque[dict[str, Any]] = deque(
            maxlen=max(1, int(self._config.recent_log_max))
        )
        self._on_log = on_log
        self._now_mono = now_mono or time.monotonic
        self._sleep = sleep or time.sleep
        self._rcon_factory = rcon_factory or self._default_rcon_factory
        self._last_send_mono: float | None = None
        self._transitions: int = 0

    @staticmethod
    def _default_rcon_factory(cfg: RconConfig):
        return RconClient(cfg.host, cfg.port, cfg.password, timeout=cfg.timeout)

    def _emit(self, kind: str, **fields: Any) -> dict[str, Any]:
        entry: dict[str, Any] = {"ts_mono": self._now_mono(), "kind": kind, **fields}
        with self._lock:
            self._recent_log.append(entry)
            cb = self._on_log
        if cb is not None:
            try:
                cb(dict(entry))
            except Exception:
                logger.exception("session on_log callback failed")
        return entry

    def _record_transition(self, name: str, reason: str, **fields: Any) -> dict[str, Any]:
        with self._lock:
            self._transitions += 1
            self._status.last_transition = name
            self._status.last_transition_reason = reason
            transition_no = self._transitions
            state = {
                "running": self._status.running,
                "paused": self._status.paused,
                "armed": self._status.armed,
                "simulation": self._status.simulation,
            }
        return self._emit(
            "session_transition",
            transition=name,
            reason=reason,
            transition_no=transition_no,
            state=state,
            **fields,
        )

    def start(self) -> None:
        with self._lock:
            if self._running:
                self._record_transition("start", "already_running")
                return
            self._stop_event.clear()
            self._wake_event.set()
            self._running = True
            self._status.running = True
            self._worker = threading.Thread(
                target=self._worker_loop, name="bridge-session-worker", daemon=True
            )
            self._worker.start()
        self._record_transition("start", "requested")
        self._emit("session_started")

    def stop(self, *, clear_pending: bool = True) -> None:
        worker = None
        with self._lock:
            if not self._running:
                if clear_pending:
                    n = self._clear_queue_locked(reason="stopped_while_idle")
                    if n:
                        self._emit("pending_cleared", reason="stopped_while_idle", count=n)
                self._record_transition("stop", "already_stopped", clear_pending=clear_pending)
                return
            self._running = False
            self._status.running = False
            self._stop_event.set()
            self._wake_event.set()
            worker = self._worker
            self._worker = None
        self._record_transition("stop", "requested", clear_pending=clear_pending)
        self._emit("session_stopping", clear_pending=clear_pending)
        try:
            self._queue.put_nowait(None)
        except queue.Full:
            pass
        if worker is not None:
            worker.join(timeout=5.0)
        cleared = 0
        if clear_pending:
            with self._lock:
                cleared = self._clear_queue_locked(reason="stopped")
            if cleared:
                self._emit("pending_cleared", reason="stopped", count=cleared)
        self._record_transition("stop", "completed", clear_pending=clear_pending, cleared=cleared)
        self._emit("session_stopped")

    def pause(self) -> None:
        with self._lock:
            already = self._paused
            self._paused = True
            self._status.paused = True
            n = self._clear_queue_locked(reason="paused")
        self._wake_event.set()
        if n:
            self._emit("pending_cleared", reason="paused", count=n)
        self._record_transition("pause", "already_paused" if already else "requested", cleared=n)
        self._emit("session_paused")

    def resume(self) -> None:
        with self._lock:
            already_running = not self._paused
            self._paused = False
            self._status.paused = False
        self._wake_event.set()
        self._record_transition("resume", "already_resumed" if already_running else "requested")
        self._emit("session_resumed")

    def arm(self) -> None:
        with self._lock:
            already = self._armed
            self._armed = True
            self._status.armed = True
        self._record_transition("arm", "already_armed" if already else "requested")
        self._emit("session_armed")

    def disarm(self) -> None:
        with self._lock:
            already = not self._armed
            self._armed = False
            self._status.armed = False
            n = self._clear_queue_locked(reason="disarmed")
        self._wake_event.set()
        if n:
            self._emit("pending_cleared", reason="disarmed", count=n)
        self._record_transition("disarm", "already_disarmed" if already else "requested", cleared=n)
        self._emit("session_disarmed")

    def set_simulation(self, enabled: bool) -> None:
        enabled = bool(enabled)
        with self._lock:
            changed = self._simulation != enabled
            self._simulation = enabled
            self._status.simulation = enabled
        self._record_transition(
            "simulation",
            "changed" if changed else "unchanged",
            simulation=enabled,
        )
        self._emit("simulation_changed", simulation=enabled)

    def clear_pending(self, reason: str = "cleared") -> int:
        with self._lock:
            n = self._clear_queue_locked(reason=reason)
        self._emit("pending_cleared", reason=reason, count=n)
        return n

    def _clear_queue_locked(self, reason: str) -> int:
        n = 0
        try:
            while True:
                item = self._queue.get_nowait()
                if item is None:
                    continue
                n += 1
                self._status.dropped += 1
        except queue.Empty:
            pass
        self._status.queue_size = self._queue.qsize()
        if n:
            logger.debug("cleared %s pending items reason=%s", n, reason)
        return n

    def update_rules(self, ruleset: list[rules.Rule]) -> None:
        with self._lock:
            self._rules = list(ruleset)
            self._state = rules.RuleState()
        self._emit("rules_updated", count=len(self._rules))

    def update_rcon_config(self, rcon: RconConfig) -> None:
        with self._lock:
            self._rcon = rcon
        self._emit("rcon_config_updated", host=rcon.host, port=rcon.port)

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            self._status.queue_size = self._queue.qsize()
            return {
                "running": self._status.running,
                "paused": self._status.paused,
                "armed": self._status.armed,
                "simulation": self._status.simulation,
                "queue_size": self._status.queue_size,
                "processed": self._status.processed,
                "fired": self._status.fired,
                "sent": self._status.sent,
                "simulated": self._status.simulated,
                "failed": self._status.failed,
                "uncertain": self._status.uncertain,
                "dropped": self._status.dropped,
                "ignored": self._status.ignored,
                "last_transition": self._status.last_transition,
                "last_transition_reason": self._status.last_transition_reason,
                "transitions": self._transitions,
            }

    def get_recent_log(self, limit: int | None = None) -> list[dict[str, Any]]:
        with self._lock:
            items = list(self._recent_log)
        if limit is not None:
            return items[-max(0, int(limit)) :]
        return items

    @staticmethod
    def _to_rules_live_event(event: Any) -> rules.LiveEvent:
        if isinstance(event, rules.LiveEvent):
            return event
        if isinstance(event, dict):
            return rules.LiveEvent(
                event=str(event.get("event", "")),
                data=dict(event.get("data") or {}),
                raw=dict(event.get("raw") or {}),
                ts_mono=event.get("ts_mono"),
            )
        raise ValueError("event must be rules.LiveEvent or dict")

    @staticmethod
    def _to_actions_live_event(src: rules.LiveEvent, decision_payload: dict[str, Any]) -> actions.LiveEvent:
        data = src.data
        user = data.get("uniqueId", data.get("user", "anonimo"))
        gift = data.get("giftName", data.get("gift", "anonimo"))
        count = decision_payload.get("count")
        if count is None:
            count = data.get("repeatCount", data.get("likeCount", data.get("count", 1)))
        return actions.LiveEvent(user=user, gift=gift, count=count)

    def handle_event(self, event: Any) -> dict[str, Any]:
        rlev = self._to_rules_live_event(event)
        now_mono = float(self._now_mono())
        with self._lock:
            armed = self._armed
            paused = self._paused
            running = self._running
            ruleset = list(self._rules)
        decisions = rules.evaluate_event(rlev, ruleset, self._state, now_mono)
        summary: dict[str, Any] = {
            "event": rlev.event,
            "decisions": [],
            "enqueued": 0,
            "dropped_by_state": False,
        }
        for dec in decisions:
            dct = {
                "rule_id": dec.rule_id,
                "fired": dec.fired,
                "reason": dec.reason,
                "action_ref": dec.action_ref,
                "payload": dict(dec.payload or {}),
            }
            summary["decisions"].append(dct)
            with self._lock:
                self._status.processed += 1
            if not dec.fired:
                with self._lock:
                    self._status.ignored += 1
                self._emit("decision_ignored", **dct)
                continue
            with self._lock:
                self._status.fired += 1
            try:
                aev = self._to_actions_live_event(rlev, dec.payload or {})
                rendered = actions.render_action(aev, actions.Rule(action_ref=str(dec.action_ref)))
            except Exception as exc:
                self._emit("render_failed", rule_id=dec.rule_id, action_ref=dec.action_ref, error=str(exc))
                logger.exception("render failed")
                continue
            if (not armed) or paused or (not running):
                summary["dropped_by_state"] = True
                reasons = []
                if not running:
                    reasons.append("not_running")
                if not armed:
                    reasons.append("not_armed")
                if paused:
                    reasons.append("paused")
                reason = ",".join(reasons) or "unknown"
                with self._lock:
                    self._status.dropped += 1
                self._emit(
                    "action_dropped",
                    rule_id=dec.rule_id,
                    action_ref=dec.action_ref,
                    reason=reason,
                    armed=armed,
                    paused=paused,
                    running=running,
                )
                continue
            item = {
                "rule_id": dec.rule_id,
                "action_ref": dec.action_ref,
                "command": rendered.command,
                "payload": dict(dec.payload or {}),
                "event": rlev.event,
            }
            try:
                self._queue.put_nowait(item)
                with self._lock:
                    self._status.queue_size = self._queue.qsize()
                summary["enqueued"] += 1
                self._emit("action_enqueued", **item)
            except queue.Full:
                with self._lock:
                    self._status.dropped += 1
                    self._status.queue_size = self._queue.qsize()
                self._emit("queue_full_drop", **item)
        return summary

    def _rate_limit_wait(self) -> None:
        rl = float(self._config.rate_limit_s)
        if rl <= 0:
            return
        with self._lock:
            last = self._last_send_mono
        if last is None:
            return
        elapsed = self._now_mono() - last
        if elapsed < rl:
            self._sleep(rl - elapsed)

    def _worker_loop(self) -> None:
        while not self._stop_event.is_set():
            if self._paused:
                self._wake_event.wait(timeout=0.2)
                self._wake_event.clear()
                continue
            try:
                item = self._queue.get(timeout=0.2)
            except queue.Empty:
                continue
            if item is None:
                continue
            if self._stop_event.is_set():
                break
            self._rate_limit_wait()
            if self._stop_event.is_set():
                break
            with self._lock:
                sim = self._simulation
                rconf = self._rcon
                self._status.queue_size = self._queue.qsize()
            self._emit("action_execute_start", **item)
            if sim:
                self._sleep(0.01)
                with self._lock:
                    self._status.simulated += 1
                    self._last_send_mono = self._now_mono()
                self._emit("action_simulated", reason="simulation_enabled", **item)
                continue
            try:
                client = self._rcon_factory(rconf)
            except Exception as exc:
                with self._lock:
                    self._status.failed += 1
                    self._last_send_mono = self._now_mono()
                self._emit("action_failed", reason="rcon_factory_error", error=str(exc), **item)
                continue
            try:
                with client as cli:
                    cli.command(item["command"])
                with self._lock:
                    self._status.sent += 1
                    self._last_send_mono = self._now_mono()
                self._emit("action_sent", **item)
            except socket.timeout as exc:
                # Timeout after send: uncertain (server may have executed). No retry.
                with self._lock:
                    self._status.uncertain += 1
                    self._last_send_mono = self._now_mono()
                self._emit(
                    "action_uncertain_timeout",
                    reason="timeout_after_send_no_retry",
                    error=str(exc),
                    **item,
                )
            except RconError as exc:
                with self._lock:
                    self._status.failed += 1
                    self._last_send_mono = self._now_mono()
                self._emit("action_failed", reason="rcon_error", error=str(exc), **item)
            except Exception as exc:
                with self._lock:
                    self._status.failed += 1
                    self._last_send_mono = self._now_mono()
                self._emit("action_failed", reason="unexpected", error=str(exc), **item)
