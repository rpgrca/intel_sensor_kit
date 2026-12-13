"""Daemon configuration and the background tick/history loop."""

from __future__ import annotations

import argparse
import errno
import json
import sqlite3
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Protocol

from . import protocol
from .agent import Agent, KitConfig, KitState
from .api import Api
from .events import EventBus
from .history import HistoryStore
from .server import ServerBindError, make_server

EXIT_BIND_FAILED = 98
EXIT_CONFIG_FAILED = 78


class StopEvent(Protocol):
    def is_set(self) -> bool: ...


@dataclass(frozen=True)
class DaemonConfig:
    """Static daemon configuration."""

    kits: tuple[KitConfig, ...]
    api_token: str | None = None
    db_path: str = "intel_sensor_kit.sqlite3"
    http_host: str = "127.0.0.1"
    http_port: int = 8787
    tick_interval: float = 1.0


def load_config(path: str | Path) -> DaemonConfig:
    """Load a JSON daemon configuration."""
    config_path = Path(path)
    try:
        data = json.loads(config_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as err:
        raise ValueError(f"invalid JSON in {config_path}: {err}") from err

    if not isinstance(data, dict):
        raise TypeError("configuration root must be an object")

    raw_kits = data.get("kits")
    if not isinstance(raw_kits, list) or not raw_kits:
        raise ValueError("configuration must contain a non-empty 'kits' list")

    kits: list[KitConfig] = []
    names: set[str] = set()
    for index, raw_kit in enumerate(raw_kits):
        if not isinstance(raw_kit, dict):
            raise TypeError(f"kit #{index} must be an object")
        name = _required_str(raw_kit, "name", f"kit #{index}")
        host = _required_str(raw_kit, "host", f"kit #{index}")
        mac = _required_str(raw_kit, "mac", f"kit #{index}")
        if name in names:
            raise ValueError(f"duplicate kit name: {name}")
        names.add(name)

        kits.append(
            KitConfig(
                name=name,
                host=host,
                mac=mac,
                poll_interval=float(raw_kit.get("poll_interval", 5.0)),
                subscribe_interval=float(raw_kit.get("subscribe_interval", 120.0)),
                offline_after=float(raw_kit.get("offline_after", 15.0)),
                ir_interval=float(raw_kit.get("ir_interval", 60.0)),
                battery_low_mv=int(raw_kit.get("battery_low_mv", 3500)),
                sample_interval=float(raw_kit.get("sample_interval", 60.0)),
            )
        )

    raw_http = data.get("http", {})
    if not isinstance(raw_http, dict):
        raise TypeError("'http' must be an object")

    api_token = data.get("api_token")
    if api_token is not None and not isinstance(api_token, str):
        raise ValueError("'api_token' must be a string or null")

    tick_interval = float(data.get("tick_interval", 1.0))
    if tick_interval <= 0:
        raise ValueError("'tick_interval' must be positive")

    return DaemonConfig(
        kits=tuple(kits),
        api_token=api_token,
        db_path=str(data.get("db_path", "intel_sensor_kit.sqlite3")),
        http_host=str(raw_http.get("host", "127.0.0.1")),
        http_port=int(raw_http.get("port", 8787)),
        tick_interval=tick_interval,
    )


class Daemon:
    """Periodic agent driver that records status changes to history."""

    def __init__(
        self,
        agent: Agent,
        history: HistoryStore,
        *,
        clock: Callable[[], float] = time.monotonic,
        wall_clock: Callable[[], float] = time.time,
        tick_interval: float = 1.0,
        sleep: Callable[[float], None] = time.sleep,
        event_bus: EventBus | None = None,
    ) -> None:
        self.agent = agent
        self.history = history
        self._clock = clock
        self._wall_clock = wall_clock
        self.tick_interval = tick_interval
        self._sleep = sleep
        self.event_bus = event_bus
        self._last_signature: dict[str, tuple[object, ...]] = {}
        self._last_ir_signature: dict[str, tuple[object, ...]] = {}
        self._last_setup_signature: dict[str, tuple[object, ...]] = {}
        self._enumerated = False
        setter = getattr(self.agent, "set_log_sink", None)
        if setter is not None:
            setter(self._record_cloud_log)

    def _record_cloud_log(
        self,
        state: KitState | None,
        header: protocol.Header,
        data: bytes,
        address: tuple[str, int],
        timestamp: float,
    ) -> None:
        """Persist one cloud/telemetry packet for the log API/UI."""
        kind = protocol.cloud_log_kind(data, header)
        if kind is None:
            return
        self.history.add_log(
            timestamp=timestamp,
            kit=state.config.name if state is not None else None,
            source_ip=address[0],
            source_mac=protocol.format_mac(header.source_mac),
            command=header.command,
            subcommand=(
                data[17] if len(data) > protocol.HEADER_SIZE else None
            ),
            kind=kind,
            text=(
                protocol.parse_debug(data)
                if header.command == protocol.CMD_DEBUG
                else None
            ),
            raw_hex=data.hex(),
        )

    def tick_once(self, now: float | None = None) -> None:
        """Run one agent tick and persist changed statuses."""
        timestamp = self._clock() if now is None else now
        wall_timestamp = self._wall_clock()

        if not self._enumerated:
            self.agent.enumerate_all()
            self._enumerated = True

        for name, state in self.agent.states.items():
            interval = state.config.ir_interval
            if state.ir_status is not None and not state.ir_status.present:
                interval = min(interval, 15.0)
            if (
                state.last_ir_query is None
                or timestamp - state.last_ir_query >= interval
            ):
                self.agent.query_ir(name)
                state.last_ir_query = timestamp

        self.agent.tick(timestamp)

        for name, state in self.agent.states.items():
            status = state.status
            if status is None:
                continue

            signature = (
                status.mode,
                status.fan,
                status.flags,
                status.measured_temperature,
                status.target_temperature,
                status.timer_on_minutes,
                status.timer_off_minutes,
                state.online,
            )
            changed = self._last_signature.get(name) != signature
            interval = state.config.sample_interval
            sample_due = interval > 0 and (
                state.last_sample is None
                or timestamp - state.last_sample >= interval
            )
            if not changed and not sample_due:
                continue

            self.history.record(
                name,
                status,
                timestamp=wall_timestamp,
                online=state.online,
            )
            state.last_sample = timestamp

            if changed:
                self._last_signature[name] = signature
                if self.event_bus is not None:
                    self.event_bus.publish(
                        {
                            "type": "update",
                            "kit": name,
                            "timestamp": wall_timestamp,
                        }
                    )

        for name, state in self.agent.states.items():
            ir = state.ir_status
            if ir is None:
                continue
            signature = (ir.rssi, ir.battery, ir.ir_mac)
            if self._last_ir_signature.get(name) == signature:
                continue
            self._last_ir_signature[name] = signature
            if self.event_bus is not None:
                self.event_bus.publish(
                    {
                        "type": "update",
                        "kit": name,
                        "timestamp": wall_timestamp,
                    }
                )

        for name, state in self.agent.states.items():
            signature = (
                state.learn_mode,
                state.detected_codec,
                state.configured_codec,
                state.configured_sensor,
            )
            previous = self._last_setup_signature.get(name)
            self._last_setup_signature[name] = signature
            if previous is None or previous == signature:
                continue
            if self.event_bus is not None:
                self.event_bus.publish(
                    {
                        "type": "update",
                        "kit": name,
                        "timestamp": wall_timestamp,
                    }
                )

    def run(
        self,
        max_ticks: int | None = None,
        stop_event: StopEvent | None = None,
    ) -> int:
        """Run the tick loop until stopped or ``max_ticks`` is reached."""
        ticks = 0
        while True:
            if stop_event is not None and stop_event.is_set():
                break
            self.tick_once()
            ticks += 1
            if max_ticks is not None and ticks >= max_ticks:
                break
            self._sleep(self.tick_interval)
        return ticks

    def close(self) -> None:
        """Close history and the agent transport."""
        self.history.close()
        self.agent.close()


def build_runtime(config: DaemonConfig) -> tuple[Daemon, Api, ThreadingHTTPServer]:
    """Wire the agent, history, API, and HTTP server."""
    agent = Agent(config.kits)
    try:
        history = HistoryStore(config.db_path)
    except BaseException:
        agent.close()
        raise

    try:
        event_bus = EventBus()
        daemon = Daemon(
            agent,
            history,
            tick_interval=config.tick_interval,
            event_bus=event_bus,
        )
        api = Api(
            agent,
            history,
            token=config.api_token,
            event_bus=event_bus,
        )
        server = make_server(api, config.http_host, config.http_port)
    except BaseException:
        history.close()
        agent.close()
        raise

    return daemon, api, server


def main(argv: list[str] | None = None) -> int:
    """Run the daemon and HTTP server until interrupted."""
    parser = argparse.ArgumentParser(
        prog="intel-sensor-kit-daemon",
        description="Run the intel_sensor_kit home agent and REST API.",
    )
    parser.add_argument("--config", required=True, help="path to the JSON config")
    args = parser.parse_args(argv)

    try:
        config = load_config(args.config)
    except (OSError, ValueError, TypeError) as error:
        print(
            f"intel-sensor-kit: cannot load config {args.config}: {error}",
            file=sys.stderr,
        )
        return EXIT_CONFIG_FAILED

    try:
        daemon, _api, server = build_runtime(config)
    except ServerBindError as error:
        print(
            f"intel-sensor-kit: cannot bind to "
            f"{error.host}:{error.port}: {error.reason}",
            file=sys.stderr,
        )
        if error.errno == errno.EADDRINUSE:
            hint = (
                "Another daemon may already be running. Stop it, or change "
                "http.host/http.port in the config."
            )
        else:
            hint = (
                "Check http.host/http.port in the config and that the "
                "daemon can use this address."
            )
        print(hint, file=sys.stderr)
        return EXIT_BIND_FAILED
    except (sqlite3.Error, OSError) as error:
        print(
            f"intel-sensor-kit: startup failed: {error}",
            file=sys.stderr,
        )
        print(
            "Check db_path, UDP port 20911, and file permissions.",
            file=sys.stderr,
        )
        return EXIT_BIND_FAILED
    except (ValueError, TypeError) as error:
        print(
            f"intel-sensor-kit: invalid configuration: {error}",
            file=sys.stderr,
        )
        return EXIT_CONFIG_FAILED

    stop = threading.Event()
    thread = threading.Thread(
        target=daemon.run,
        kwargs={"stop_event": stop},
        daemon=True,
    )
    thread.start()
    print(
        f"intel-sensor-kit daemon listening on "
        f"http://{config.http_host}:{config.http_port}"
    )

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        thread.join(timeout=5)
        server.server_close()
        daemon.close()

    return 0


def _required_str(mapping: dict[str, object], key: str, context: str) -> str:
    value = mapping.get(key)
    if not isinstance(value, str) or not value:
        raise ValueError(f"{context} is missing a non-empty '{key}'")
    return value


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
