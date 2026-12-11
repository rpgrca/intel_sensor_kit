"""Shared test helpers: fake transport and packet builders."""

from __future__ import annotations

from collections import deque
from collections.abc import Callable

from intel_sensor_kit import protocol

HOST = "192.168.1.50"
HOST2 = "192.168.1.51"
MAC = bytes.fromhex("accf2377fbfe")
MAC2 = bytes.fromhex("accf2377e65e")
IR_MAC = "fe:46:10:3e:8b:aa"
ENUM_TEXT = (
    "HPA-4911,1.0.0.17,HPA-4911-BLE,1.0.0.4,"
    "HPA-4910,1.0.0.7,HPA-4910-BIOS,1.5"
)

Response = tuple[bytes, tuple[str, int]]
Responder = Callable[[bytes, tuple[str, int]], list[Response]]


class FakeTransport:
    """Transport double that records writes and replays queued responses."""

    def __init__(self, responder: Responder | None = None, *, fail_send: bool = False) -> None:
        self.responder = responder
        self.fail_send = fail_send
        self.sent: list[tuple[bytes, tuple[str, int]]] = []
        self.queue: deque[Response] = deque()
        self.closed = False

    def send(self, data: bytes, address: tuple[str, int]) -> None:
        if self.fail_send:
            raise OSError("send failed")
        self.sent.append((data, address))
        if self.responder is not None:
            self.queue.extend(self.responder(data, address))

    def recv(self, timeout: float) -> Response | None:
        del timeout
        return self.queue.popleft() if self.queue else None

    def close(self) -> None:
        self.closed = True


def ack_for(request: bytes) -> bytes:
    return protocol.build_header(
        destination_mac=request[1:7],
        sequence=request[13],
        command=protocol.CMD_ACK,
        source_mac=request[7:13],
    )


def nak_for(request: bytes) -> bytes:
    return protocol.build_header(
        destination_mac=request[1:7],
        sequence=request[13],
        command=protocol.CMD_NAK,
        source_mac=request[7:13],
    )


def status_packet(
    *,
    source_mac: bytes = MAC,
    mode: int = protocol.MODE_OFF,
    fan: int = protocol.FAN_LOW,
    flags: int = 0x10,
    measured: float = 24.30,
    target: float = 22.00,
    sequence: int = 0x91,
) -> bytes:
    return (
        protocol.build_header(
            protocol.MAC_NONE,
            sequence,
            protocol.CMD_STATUS,
            source_mac=source_mac,
            source_endpoint=1,
        )
        + bytes([6, mode, fan, flags])
        + round(measured * 100).to_bytes(2, "little", signed=True)
        + round(target * 100).to_bytes(2, "little", signed=True)
        + bytes(4)
    )


def ir_status_packet(
    *,
    source_mac: bytes = MAC,
    rssi: int = 71,
    battery: int = 3723,
    ir_mac: str = IR_MAC,
    sequence: int = 0x92,
) -> bytes:
    return (
        protocol.build_header(
            protocol.MAC_NONE,
            sequence,
            protocol.CMD_CUSTOM,
            source_mac=source_mac,
        )
        + bytes([protocol.CUSTOM_IR_STATUS, rssi])
        + battery.to_bytes(2, "little")
        + bytes(26)
        + protocol.parse_mac(ir_mac)
    )


def codec_packet(
    *,
    source_mac: bytes = MAC,
    codec: int = 60,
    sequence: int = 0x95,
) -> bytes:
    return (
        protocol.build_header(
            protocol.MAC_NONE,
            sequence,
            protocol.CMD_CUSTOM,
            source_mac=source_mac,
        )
        + bytes([protocol.CUSTOM_CODEC_NOTIFICATION, codec])
    )


def debug_packet(text: str, *, source_mac: bytes = MAC, sequence: int = 0xF5) -> bytes:
    return (
        protocol.build_header(
            protocol.MAC_NONE,
            sequence,
            protocol.CMD_DEBUG,
            source_mac=source_mac,
        )
        + text.encode("ascii")
    )


def enum_packet(
    source_mac: bytes = MAC,
    *,
    sequence: int = 0x77,
    text: str = ENUM_TEXT,
) -> bytes:
    return (
        protocol.build_header(
            protocol.MAC_NONE,
            sequence,
            protocol.CMD_JOIN,
            source_mac=source_mac,
        )
        + bytes([protocol.JOIN_ENUMERATE_RESPONSE])
        + text.encode("ascii")
    )
