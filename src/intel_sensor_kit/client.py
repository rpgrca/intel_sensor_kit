"""High-level client for a single HPA-4911 WiFi base.

The client is synchronous and transport-agnostic. It does not subscribe,
poll, or reconnect in the background; those policies belong to the caller
(CLI, agent, tests).
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from . import protocol
from .transport import Transport, UdpTransport


@dataclass(frozen=True)
class Device:
    """A discovered WiFi base."""

    host: str
    mac: bytes
    model: str
    firmware: str


class BGHClient:
    """Synchronous client for one kit."""

    def __init__(
        self,
        host: str,
        mac: str | bytes,
        *,
        transport: Transport | None = None,
        port: int = 20910,
        timeout: float = 3.0,
        sequence_source: Callable[[], int] | None = None,
    ) -> None:
        self.host = host
        self.mac = protocol.parse_mac(mac)
        self.port = port
        self.timeout = timeout
        self.transport: Transport = transport if transport is not None else UdpTransport()
        self._sequence_source = sequence_source
        self._sequence = 0

        self._status: protocol.Status | None = None
        self._mode = protocol.MODE_OFF
        self._fan = protocol.FAN_LOW
        self._flags = 0
        self._target_temperature = 24.0

    @property
    def current_status(self) -> protocol.Status | None:
        return self._status

    @property
    def current_mode(self) -> int:
        return self._mode

    @property
    def current_fan(self) -> int:
        return self._fan

    @property
    def current_flags(self) -> int:
        return self._flags

    @property
    def current_temperature(self) -> float:
        """Target temperature (setpoint)."""
        return self._target_temperature

    @property
    def target_temperature(self) -> float:
        return self._target_temperature

    @property
    def measured_temperature(self) -> float | None:
        return self._status.measured_temperature if self._status is not None else None

    @property
    def is_on(self) -> bool:
        if self._status is not None:
            return self._status.is_on
        return self._mode != protocol.MODE_OFF

    def apply_status(self, status: protocol.Status) -> None:
        """Update the cached state from a status report."""
        self._status = status
        self._mode = status.mode
        self._fan = status.fan
        self._flags = status.flags
        self._target_temperature = status.target_temperature

    def subscribe(self) -> bool:
        """Subscribe to status broadcasts."""
        sequence = self._next_sequence()
        self._send(protocol.build_join(self.mac, sequence, protocol.JOIN_SUBSCRIBE))
        return self._wait_ack(sequence)

    def poll(self) -> protocol.Status | None:
        """Request and parse one status report."""
        sequence = self._next_sequence()
        self._send(protocol.build_poll(self.mac, sequence))
        status = self._wait_for(protocol.parse_status)
        if status is not None:
            self.apply_status(status)
        return status

    def set_mode(
        self,
        mode: int,
        *,
        fan: int | None = None,
        flags: int | None = None,
        temperature: float | None = None,
    ) -> bool:
        """Send an HVAC SetMode command and update the cached state."""
        fan = self._fan if fan is None else fan
        flags = self._flags if flags is None else flags
        temperature = self._target_temperature if temperature is None else temperature

        sequence = self._next_sequence()
        self._send(
            protocol.build_set_mode(
                self.mac,
                sequence,
                mode=mode,
                fan=fan,
                flags=flags,
                temperature=temperature,
            )
        )

        self._mode = mode
        self._fan = fan
        self._flags = flags
        self._target_temperature = temperature
        return True

    def turn_on(self) -> bool:
        """Turn on in cool mode, preserving fan, flags, and setpoint."""
        return self.set_mode(protocol.MODE_COOL)

    def turn_off(self) -> bool:
        """Turn off, preserving fan, flags, and setpoint."""
        return self.set_mode(protocol.MODE_OFF)

    def set_temperature(self, temperature: float) -> bool:
        """Set the target temperature."""
        return self.set_mode(self._mode, temperature=temperature)

    def set_fan(self, fan: int) -> bool:
        """Set the fan speed."""
        return self.set_mode(self._mode, fan=fan)

    def set_swing(
        self,
        *,
        horizontal: bool | None = None,
        vertical: bool | None = None,
    ) -> bool:
        """Set horizontal/vertical swing flags, leaving other flags intact."""
        flags = self._flags
        if horizontal is not None:
            flags = flags | 0x10 if horizontal else flags & ~0x10
        if vertical is not None:
            flags = flags | 0x20 if vertical else flags & ~0x20
        return self.set_mode(self._mode, flags=flags)

    def set_turbo(self, enabled: bool) -> bool:
        """Set or clear the turbo flag."""
        flags = self._flags | 0x08 if enabled else self._flags & ~0x08
        return self.set_mode(self._mode, flags=flags)

    def ir_status(self) -> protocol.IRStatus | None:
        """Query the IR unit status (RSSI, battery, IR MAC)."""
        sequence = self._next_sequence()
        self._send(
            protocol.build_custom(
                self.mac,
                sequence,
                protocol.CUSTOM_IR_STATUS,
                b"\x1e",
            )
        )
        return self._wait_for(protocol.parse_ir_status)

    def set_learn_mode(self, enabled: bool) -> bool:
        """Enter or leave IR learning mode."""
        return self._custom(protocol.CUSTOM_LEARN_MODE, bytes([1 if enabled else 0]))

    def set_codec(self, codec: int, sensor: int = 0) -> bool:
        """Store the IR codec and state-sensor type."""
        return self._custom(protocol.CUSTOM_SET_CODEC, bytes([codec, sensor]))

    def calibrate_and_store(self) -> bool:
        """Calibrate the vibration zero and store the configuration."""
        return self._custom(protocol.CUSTOM_CALIBRATE_STORE)

    def beep(self) -> bool:
        """Send the learning-mode beep frame."""
        return self.set_mode(
            protocol.MODE_OFF,
            fan=protocol.FAN_AUTO,
            flags=0xFF,
            temperature=-327.68,
        )

    def close(self) -> None:
        """Close the underlying transport."""
        self.transport.close()

    def _next_sequence(self) -> int:
        if self._sequence_source is not None:
            return self._sequence_source()
        self._sequence = (self._sequence + 1) % 256
        return self._sequence

    def _send(self, packet: bytes) -> None:
        self.transport.send(packet, (self.host, self.port))

    def _custom(self, subcommand: int, params: bytes = b"") -> bool:
        sequence = self._next_sequence()
        self._send(
            protocol.build_custom(
                self.mac,
                sequence,
                subcommand,
                params,
            )
        )
        return self._wait_ack(sequence)

    def _wait_ack(self, sequence: int, timeout: float | None = None) -> bool:
        deadline = time.monotonic() + (self.timeout if timeout is None else timeout)
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return False
            response = self.transport.recv(remaining)
            if response is None:
                return False
            data, address = response
            if address[0] != self.host or len(data) < protocol.HEADER_SIZE:
                continue
            if data[13] != sequence:
                continue
            if data[16] == protocol.CMD_ACK:
                return True
            if data[16] == protocol.CMD_NAK:
                return False

    def _wait_for(
        self,
        parser: Callable[[bytes], object | None],
        timeout: float | None = None,
    ):
        deadline = time.monotonic() + (self.timeout if timeout is None else timeout)
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return None
            response = self.transport.recv(remaining)
            if response is None:
                return None
            data, address = response
            if address[0] != self.host or len(data) < protocol.HEADER_SIZE:
                continue
            if data[1:7] != self.mac:
                continue
            parsed = parser(data)
            if parsed is not None:
                return parsed


def discover(
    hosts: Iterable[str],
    *,
    transport: Transport | None = None,
    port: int = 20910,
    timeout: float = 1.0,
) -> list[Device]:
    """Discover kits by unicast enumeration.

    Broadcast enumeration is not reliable on all networks, so callers are
    expected to provide candidate host addresses (for example from an ARP scan).
    """
    host_list = list(hosts)
    if not host_list:
        return []

    own_transport = transport is None
    transport = transport if transport is not None else UdpTransport()
    requested = set(host_list)
    counter = 0

    def next_sequence() -> int:
        nonlocal counter
        counter = (counter + 1) % 256
        return counter

    devices: dict[str, Device] = {}
    try:
        for host in host_list:
            transport.send(
                protocol.build_join(
                    protocol.MAC_BROADCAST,
                    next_sequence(),
                    protocol.JOIN_ENUMERATE_ALL,
                ),
                (host, port),
            )

        deadline = time.monotonic() + timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            response = transport.recv(remaining)
            if response is None:
                break
            data, address = response
            host = address[0]
            if host not in requested or host in devices:
                continue
            enumeration = protocol.parse_enumeration(data)
            if enumeration is None:
                continue
            header = protocol.parse_header(data)
            devices[host] = Device(
                host=host,
                mac=header.source_mac,
                model=enumeration.device_model,
                firmware=enumeration.firmware_version,
            )
    finally:
        if own_transport:
            transport.close()

    order = {host: index for index, host in enumerate(host_list)}
    return sorted(devices.values(), key=lambda device: order.get(device.host, len(order)))
