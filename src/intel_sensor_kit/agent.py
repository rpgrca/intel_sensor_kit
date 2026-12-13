"""Multi-kit state agent.

The agent owns one transport, keeps subscriptions alive, polls as a fallback,
dispatches incoming packets to the right kit, and exposes a simple synchronous
``tick()`` loop. That makes it easy to drive from a CLI, a daemon thread, or an
async wrapper without hiding timing behind sleeps.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace

from . import protocol
from .transport import Transport, UdpTransport


@dataclass(frozen=True)
class KitConfig:
    """Static configuration for one kit."""

    name: str
    host: str
    mac: str | bytes
    poll_interval: float = 5.0
    subscribe_interval: float = 120.0
    offline_after: float = 15.0
    ir_interval: float = 60.0
    battery_low_mv: int = 3500
    sample_interval: float = 60.0


@dataclass
class KitState:
    """Mutable runtime state for one kit."""

    config: KitConfig
    status: protocol.Status | None = None
    ir_status: protocol.IRStatus | None = None
    ir_status_at: float | None = None
    learn_mode: bool = False
    detected_codec: int | None = None
    detected_codec_at: float | None = None
    configured_codec: int | None = None
    configured_sensor: int | None = None
    model: str | None = None
    firmware: str | None = None
    online: bool = False
    last_seen: float | None = None
    last_subscribe: float | None = None
    last_poll: float | None = None
    last_ir_query: float | None = None
    last_sample: float | None = None
    last_error: str | None = None
    failures: int = 0


CloudLogHandler = Callable[
    [KitState | None, protocol.Header, bytes, tuple[str, int], float],
    None,
]


class Agent:
    """Synchronous multi-kit state machine."""

    def __init__(
        self,
        configs: Iterable[KitConfig],
        *,
        transport: Transport | None = None,
        clock: Callable[[], float] = time.monotonic,
        wall_clock: Callable[[], float] = time.time,
        port: int = 20910,
        sequence_source: Callable[[], int] | None = None,
        on_update: Callable[[KitState], None] | None = None,
    ) -> None:
        self.port = port
        self._clock = clock
        self._wall_clock = wall_clock
        self._sequence_source = sequence_source
        self._sequence = 0
        self._on_update = on_update
        self._log_sink: CloudLogHandler | None = None
        self._transport: Transport = transport if transport is not None else UdpTransport()
        self._kits: dict[str, KitState] = {}
        self._by_mac: dict[bytes, KitState] = {}
        self._by_host: dict[str, KitState] = {}

        for config in configs:
            self.add_kit(config)

    @property
    def states(self) -> dict[str, KitState]:
        """Return the mutable state map keyed by kit name."""
        return self._kits

    @property
    def on_update(self) -> Callable[[KitState], None] | None:
        return self._on_update

    @on_update.setter
    def on_update(self, callback: Callable[[KitState], None] | None) -> None:
        self._on_update = callback

    def set_log_sink(self, callback: CloudLogHandler | None) -> None:
        """Set the callback invoked for cloud/telemetry packets."""
        self._log_sink = callback

    def add_kit(self, config: KitConfig) -> KitState:
        """Register a kit. Names and MACs must be unique."""
        if config.name in self._kits:
            raise ValueError(f"duplicate kit name: {config.name}")

        mac = protocol.parse_mac(config.mac)
        if mac in self._by_mac:
            raise ValueError(f"duplicate kit MAC: {protocol.format_mac(mac)}")

        normalized = replace(config, mac=mac)
        state = KitState(config=normalized)
        self._kits[config.name] = state
        self._by_mac[mac] = state
        self._by_host.setdefault(config.host, state)
        return state

    def get_state(self, name: str) -> KitState:
        """Return the state for a kit name."""
        return self._kits[name]

    def tick(self, now: float | None = None) -> None:
        """Run one scheduling and dispatch cycle."""
        timestamp = self._now(now)

        for state in self._kits.values():
            config = state.config

            if (
                state.last_subscribe is None
                or timestamp - state.last_subscribe >= config.subscribe_interval
            ):
                sent = self._send_join(state, protocol.JOIN_SUBSCRIBE)
                state.last_subscribe = timestamp
                if not sent:
                    continue

            if self._should_poll(state, timestamp):
                self._send_poll(state)
                state.last_poll = timestamp

            if (
                state.online
                and state.last_seen is not None
                and timestamp - state.last_seen > config.offline_after
            ):
                state.online = False
                self._notify(state)

        self.drain(timestamp)

    def drain(self, now: float | None = None) -> None:
        """Read and dispatch all currently available packets."""
        timestamp = self._now(now)
        while True:
            response = self._transport.recv(0)
            if response is None:
                return
            data, address = response
            self.handle_packet(data, address, now=timestamp)

    def handle_packet(
        self,
        data: bytes,
        address: tuple[str, int],
        *,
        now: float | None = None,
    ) -> None:
        """Dispatch one packet to the matching kit."""
        if len(data) < protocol.HEADER_SIZE:
            return

        try:
            header = protocol.parse_header(data)
        except ValueError:
            return

        state = self._by_mac.get(header.source_mac)
        if state is None:
            state = self._by_host.get(address[0])
        if (
            self._log_sink is not None
            and protocol.cloud_log_kind(data, header) is not None
        ):
            self._log_sink(
                state,
                header,
                data,
                address,
                self._wall_clock(),
            )
        if state is None:
            return

        timestamp = self._now(now)
        changed = False

        if not state.online:
            state.online = True
            changed = True
        state.last_seen = timestamp
        state.last_error = None
        state.failures = 0

        status = protocol.parse_status(data)
        if status is not None:
            state.status = status
            changed = True

        enumeration = protocol.parse_enumeration(data)
        if enumeration is not None:
            state.model = enumeration.device_model
            state.firmware = enumeration.firmware_version
            changed = True

        ir_status = protocol.parse_ir_status(data)
        if ir_status is not None:
            state.ir_status = ir_status
            state.ir_status_at = self._wall_clock()
            changed = True

        codec = protocol.parse_codec_notification(data)
        if codec is not None:
            state.detected_codec = codec
            state.detected_codec_at = self._wall_clock()
            changed = True

        debug = protocol.parse_debug(data)
        if debug is not None and debug.upper().startswith("LEARN MODE="):
            value = debug.split("=", 1)[1].strip().upper()
            state.learn_mode = value == "TRUE"
            changed = True

        if changed:
            self._notify(state)

    def subscribe(self, name: str) -> bool:
        """Force a subscription for one kit."""
        state = self.get_state(name)
        sent = self._send_join(state, protocol.JOIN_SUBSCRIBE)
        state.last_subscribe = self._now(None)
        return sent

    def poll(self, name: str) -> bool:
        """Force a status poll for one kit."""
        state = self.get_state(name)
        sent = self._send_poll(state)
        state.last_poll = self._now(None)
        return sent

    def enumerate(self, name: str) -> bool:
        """Send an enumeration request for one kit."""
        state = self.get_state(name)
        return self._send_join(state, protocol.JOIN_ENUMERATE_ALL)

    def resync(self, name: str) -> dict[str, bool]:
        """Force subscribe, model/firmware enumeration, and a status poll."""
        state = self.get_state(name)
        subscribe = self._send_join(state, protocol.JOIN_SUBSCRIBE)
        enumerate_sent = self._send_join(state, protocol.JOIN_ENUMERATE_ALL)
        poll_sent = self._send_poll(state)
        now = self._now(None)
        if subscribe:
            state.last_subscribe = now
        if poll_sent:
            state.last_poll = now
        return {
            "subscribe": subscribe,
            "enumerate": enumerate_sent,
            "poll": poll_sent,
        }

    def enumerate_all(self) -> int:
        """Send an enumeration request to every kit."""
        return sum(
            1
            for state in self._kits.values()
            if self._send_join(state, protocol.JOIN_ENUMERATE_ALL)
        )

    def query_ir(self, name: str) -> bool:
        """Ask one kit to report its IR-unit status."""
        return self._send_custom(name, protocol.CUSTOM_IR_STATUS, b"\x1e")

    def query_ir_all(self) -> int:
        """Ask every kit to report its IR-unit status."""
        return sum(
            1
            for name in self._kits
            if self._send_custom(name, protocol.CUSTOM_IR_STATUS, b"\x1e")
        )

    def set_mode(
        self,
        name: str,
        mode: int,
        *,
        fan: int | None = None,
        flags: int | None = None,
        temperature: float | None = None,
    ) -> bool:
        """Send SetMode and update the optimistic cached state."""
        state = self.get_state(name)
        status = state.status

        if fan is None:
            fan = status.fan if status is not None else protocol.FAN_LOW
        if flags is None:
            flags = status.flags if status is not None else 0
        if temperature is None:
            temperature = status.target_temperature if status is not None else 24.0

        sequence = self._next_sequence()
        packet = protocol.build_set_mode(
            state.config.mac,  # type: ignore[arg-type]
            sequence,
            mode=mode,
            fan=fan,
            flags=flags,
            temperature=temperature,
        )
        sent = self._send(state, packet)
        if sent:
            state.status = protocol.Status(
                mode=mode,
                fan=fan,
                flags=flags,
                measured_temperature=(
                    status.measured_temperature if status is not None else 0.0
                ),
                target_temperature=temperature,
                timer_on_minutes=(
                    status.timer_on_minutes if status is not None else 0
                ),
                timer_off_minutes=(
                    status.timer_off_minutes if status is not None else 0
                ),
            )
            self._notify(state)
        return sent

    def turn_on(self, name: str) -> bool:
        return self.set_mode(name, protocol.MODE_COOL)

    def turn_off(self, name: str) -> bool:
        return self.set_mode(name, protocol.MODE_OFF)

    def set_temperature(self, name: str, temperature: float) -> bool:
        state = self.get_state(name)
        mode = state.status.mode if state.status is not None else protocol.MODE_OFF
        return self.set_mode(name, mode, temperature=temperature)

    def set_fan(self, name: str, fan: int) -> bool:
        state = self.get_state(name)
        mode = state.status.mode if state.status is not None else protocol.MODE_OFF
        return self.set_mode(name, mode, fan=fan)

    def set_swing(
        self,
        name: str,
        *,
        horizontal: bool | None = None,
        vertical: bool | None = None,
    ) -> bool:
        state = self.get_state(name)
        flags = state.status.flags if state.status is not None else 0
        if horizontal is not None:
            flags = flags | 0x10 if horizontal else flags & ~0x10
        if vertical is not None:
            flags = flags | 0x20 if vertical else flags & ~0x20
        mode = state.status.mode if state.status is not None else protocol.MODE_OFF
        return self.set_mode(name, mode, flags=flags)

    def set_turbo(self, name: str, enabled: bool) -> bool:
        state = self.get_state(name)
        flags = state.status.flags if state.status is not None else 0
        flags = flags | 0x08 if enabled else flags & ~0x08
        mode = state.status.mode if state.status is not None else protocol.MODE_OFF
        return self.set_mode(name, mode, flags=flags)

    def set_learn_mode(self, name: str, enabled: bool) -> bool:
        result = self._send_custom(
            name,
            protocol.CUSTOM_LEARN_MODE,
            bytes([1 if enabled else 0]),
        )
        if result:
            state = self.get_state(name)
            state.learn_mode = enabled
            self._notify(state)
        return result

    def set_codec(self, name: str, codec: int, sensor: int = 0) -> bool:
        result = self._send_custom(
            name,
            protocol.CUSTOM_SET_CODEC,
            bytes([codec, sensor]),
        )
        if result:
            state = self.get_state(name)
            state.configured_codec = codec
            state.configured_sensor = sensor
            self._notify(state)
        return result

    def calibrate_and_store(self, name: str) -> bool:
        return self._send_custom(name, protocol.CUSTOM_CALIBRATE_STORE)

    def beep(self, name: str) -> bool:
        return self.set_mode(
            name,
            protocol.MODE_OFF,
            fan=protocol.FAN_AUTO,
            flags=0xFF,
            temperature=-327.68,
        )

    def close(self) -> None:
        self._transport.close()

    def _now(self, now: float | None) -> float:
        return self._clock() if now is None else now

    def _next_sequence(self) -> int:
        if self._sequence_source is not None:
            return self._sequence_source()
        self._sequence = (self._sequence + 1) % 256
        return self._sequence

    def _should_poll(self, state: KitState, now: float) -> bool:
        if (
            state.last_seen is not None
            and now - state.last_seen < state.config.poll_interval
        ):
            return False
        if state.last_poll is None:
            return True
        return now - state.last_poll >= state.config.poll_interval

    def _send_join(self, state: KitState, subcommand: int) -> bool:
        sequence = self._next_sequence()
        packet = protocol.build_join(
            state.config.mac,  # type: ignore[arg-type]
            sequence,
            subcommand,
        )
        return self._send(state, packet)

    def _send_poll(self, state: KitState) -> bool:
        sequence = self._next_sequence()
        packet = protocol.build_poll(state.config.mac, sequence)  # type: ignore[arg-type]
        return self._send(state, packet)

    def _send_custom(self, name: str, subcommand: int, params: bytes = b"") -> bool:
        state = self.get_state(name)
        sequence = self._next_sequence()
        packet = protocol.build_custom(
            state.config.mac,  # type: ignore[arg-type]
            sequence,
            subcommand,
            params,
        )
        return self._send(state, packet)

    def _send(self, state: KitState, packet: bytes) -> bool:
        try:
            self._transport.send(packet, (state.config.host, self.port))
        except OSError as err:
            state.last_error = str(err)
            state.failures += 1
            state.online = False
            self._notify(state)
            return False
        return True

    def _notify(self, state: KitState) -> None:
        if self._on_update is not None:
            self._on_update(state)
