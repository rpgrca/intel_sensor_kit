"""Transport abstractions for the BGH protocol.

The client depends on the small ``Transport`` protocol so unit tests can use a
pure in-memory fake. ``UdpTransport`` is the real implementation.
"""

from __future__ import annotations

import socket
from typing import Protocol, TypeAlias

Address: TypeAlias = tuple[str, int]


class Transport(Protocol):
    """Minimal datagram transport used by the client."""

    def send(self, data: bytes, address: Address) -> None:
        """Send one datagram."""
        ...

    def recv(self, timeout: float) -> tuple[bytes, Address] | None:
        """Receive one datagram, or return None on timeout."""
        ...

    def close(self) -> None:
        """Release resources."""
        ...


class UdpTransport:
    """UDP socket transport bound to the status/command port."""

    def __init__(self, bind_host: str = "", bind_port: int = 20911) -> None:
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        self._sock.bind((bind_host, bind_port))

    def send(self, data: bytes, address: Address) -> None:
        self._sock.sendto(data, address)

    def recv(self, timeout: float) -> tuple[bytes, Address] | None:
        self._sock.settimeout(max(timeout, 0.0))
        try:
            data, address = self._sock.recvfrom(2048)
        except (TimeoutError, BlockingIOError):
            return None
        return data, (address[0], address[1])

    def close(self) -> None:
        self._sock.close()
