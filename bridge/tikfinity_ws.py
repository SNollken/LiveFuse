import json
import logging
import threading
import time
from dataclasses import dataclass
from typing import Callable

import websocket

from .config import BridgeConfig

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class TikFinityEvent:
    event: str
    data: dict
    raw: dict


_SECRET_KEYS = frozenset({"password", "passwd", "pwd", "senha"})


def _redact(value):
    if isinstance(value, dict):
        return {
            key: (
                "***"
                if isinstance(key, str) and key.lower() in _SECRET_KEYS
                else _redact(item)
            )
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_redact(item) for item in value]
    return value


class TikFinityWS:
    def __init__(
        self,
        ws_url: str,
        on_event: Callable[[TikFinityEvent], None],
        config: BridgeConfig,
    ) -> None:
        self.ws_url = ws_url
        self.on_event = on_event
        self.config = config
        self._backoff_s = config.reconnect_base_s
        self._reconnect_delay_s = config.reconnect_base_s
        self._reconnect = False
        self._scheduled = False
        self._stop = False
        self._app: websocket.WebSocketApp | None = None
        self._lock = threading.Lock()

    def run(self) -> None:
        while not self._stop:
            with self._lock:
                self._reconnect = False
                self._scheduled = False

            app = websocket.WebSocketApp(
                self.ws_url,
                on_open=self._on_open,
                on_message=self._on_message,
                on_error=self._on_error,
                on_close=self._on_close,
            )
            with self._lock:
                self._app = app

            try:
                app.run_forever()
            except KeyboardInterrupt:
                self.stop()
                break
            finally:
                with self._lock:
                    if self._app is app:
                        self._app = None

            with self._lock:
                reconnect = self._reconnect
                delay = self._reconnect_delay_s

            if self._stop or not reconnect:
                break

            try:
                time.sleep(delay)
            except KeyboardInterrupt:
                self.stop()
                break

    def stop(self) -> None:
        with self._lock:
            if self._stop:
                app = None
            else:
                self._stop = True
                self._reconnect = False
                app = self._app
        if app is not None:
            try:
                app.close()
            except Exception:
                logger.debug("ws close during stop failed", exc_info=True)

    def _on_open(self, ws) -> None:
        with self._lock:
            self._backoff_s = self.config.reconnect_base_s

    def _on_message(self, ws, event) -> None:
        try:
            payload = json.loads(event)
        except Exception:
            return

        if not isinstance(payload, dict):
            return

        event_name = payload.get("event")
        data = payload.get("data")
        if not isinstance(event_name, str) or not isinstance(data, dict):
            return

        message = TikFinityEvent(event=event_name, data=data, raw=payload)
        if self.config.log_all:
            logger.info(
                "event=%s data=%s", message.event, json.dumps(_redact(message.data))
            )
        self.on_event(message)

    def _on_error(self, ws, error) -> None:
        self._schedule_reconnect()

    def _on_close(self, ws, close_status_code=None, close_msg=None) -> None:
        self._schedule_reconnect()

    def _schedule_reconnect(self) -> None:
        with self._lock:
            if self._scheduled or self._stop:
                return
            self._scheduled = True
            self._reconnect = True
            self._reconnect_delay_s = self._backoff_s
            self._backoff_s = min(
                self._backoff_s * 2, self.config.reconnect_max_s
            )
