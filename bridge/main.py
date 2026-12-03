"""Entrypoint: TikFinity WebSocket -> mapping -> RCON (or dry-run)."""

from __future__ import annotations

import argparse
import logging
import sys
import time
from dataclasses import replace

from .config import load_config
from .rcon import RconClient, RconError
from .mapping import map_event, UnknownEvent, UnsafeCommand
from .tikfinity_ws import TikFinityWS, TikFinityEvent

logger = logging.getLogger(__name__)


def _setup_logging(log_file: str | None) -> None:
    handlers: list[logging.Handler] = [logging.StreamHandler(sys.stdout)]
    if log_file:
        handlers.append(logging.FileHandler(log_file, encoding="utf-8"))
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=handlers,
        force=True,
    )


def _field(data: object, name: str) -> object | None:
    if isinstance(data, dict):
        return data.get(name)
    return getattr(data, name, None)


def _stop_ws(ws: TikFinityWS) -> None:
    stop = getattr(ws, "stop", None)
    if callable(stop):
        stop()
    elif hasattr(ws, "_stop"):
        # ponytail: fallback until TikFinityWS exposes public stop().
        ws._stop = True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="TikFinity -> RCON bridge")
    parser.add_argument("--config", default="config.toml", help="TOML config path")
    parser.add_argument("--dry-run", action="store_true", help="log commands, never send")
    parser.add_argument("--log-all", action="store_true", help="log every WS event")
    parser.add_argument("--log-file", default=None, help="optional log file path")
    args = parser.parse_args(argv)

    try:
        config = load_config(args.config)
    except (OSError, ValueError) as exc:
        print(f"config error: {exc}", file=sys.stderr)
        return 1

    overrides = {}
    if args.dry_run:
        overrides["dry_run"] = True
    if args.log_all:
        overrides["log_all"] = True
    if overrides:
        config = replace(config, **overrides)

    _setup_logging(args.log_file)

    dedupe: dict[tuple[object, object, object, object], float] = {}

    def on_event(evt: TikFinityEvent) -> None:
        try:
            command = map_event(evt.event, evt.data, config)
        except (UnknownEvent, UnsafeCommand) as exc:
            logger.warning("event=%s rejected: %s", evt.event, exc)
            return
        if command is None:
            return

        now = time.monotonic()
        window = config.dedupe_window_s
        for key, seen_at in list(dedupe.items()):
            if now - seen_at >= window:
                del dedupe[key]
        key = (
            evt.event,
            _field(evt.data, "uniqueId"),
            _field(evt.data, "msgId"),
            _field(evt.data, "repeatCount"),
        )
        if key in dedupe:
            logger.debug("duplicate skipped event=%s", evt.event)
            return
        dedupe[key] = now

        if config.dry_run:
            logger.info("dry-run event=%s command=%s", evt.event, command)
            return

        try:
            with RconClient(
                config.rcon_host, config.rcon_port, config.rcon_password
            ) as client:
                client.command(command)
        except RconError as exc:
            logger.error("rcon failed event=%s: %s", evt.event, exc)
            return
        logger.info("sent event=%s command=%s", evt.event, command)

    ws = TikFinityWS(config.ws_url, on_event, config)
    try:
        ws.run()
    except KeyboardInterrupt:
        _stop_ws(ws)
        logger.info("interrupted, bridge stopped")
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
