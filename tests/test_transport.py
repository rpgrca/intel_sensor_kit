"""Unit tests for the UDP transport using a mocked socket."""

from __future__ import annotations

import socket
import unittest
from unittest.mock import MagicMock, patch

from intel_sensor_kit.transport import UdpTransport


class UdpTransportTests(unittest.TestCase):
    def make_transport(self) -> tuple[UdpTransport, MagicMock]:
        with patch("intel_sensor_kit.transport.socket.socket") as socket_factory:
            sock = MagicMock()
            socket_factory.return_value = sock
            transport = UdpTransport(bind_host="0.0.0.0", bind_port=20911)
        return transport, sock

    def test_constructor_configures_socket(self) -> None:
        transport, sock = self.make_transport()

        sock.setsockopt.assert_any_call(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.setsockopt.assert_any_call(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.bind.assert_called_once_with(("0.0.0.0", 20911))
        self.assertIsNotNone(transport)

    def test_send(self) -> None:
        transport, sock = self.make_transport()

        transport.send(b"payload", ("192.168.1.50", 20910))

        sock.sendto.assert_called_once_with(b"payload", ("192.168.1.50", 20910))

    def test_recv_returns_data_and_address(self) -> None:
        transport, sock = self.make_transport()
        sock.recvfrom.return_value = (b"data", ("192.168.1.50", 20910))

        result = transport.recv(1.5)

        self.assertEqual(result, (b"data", ("192.168.1.50", 20910)))
        sock.settimeout.assert_called_once_with(1.5)

    def test_recv_returns_none_on_timeout(self) -> None:
        transport, sock = self.make_transport()
        sock.recvfrom.side_effect = TimeoutError

        self.assertIsNone(transport.recv(0.1))

    def test_recv_returns_none_on_blocking(self) -> None:
        transport, sock = self.make_transport()
        sock.recvfrom.side_effect = BlockingIOError

        self.assertIsNone(transport.recv(0.0))

    def test_recv_clamps_negative_timeout(self) -> None:
        transport, sock = self.make_transport()
        sock.recvfrom.return_value = (b"data", ("192.168.1.50", 20910))

        transport.recv(-1.0)

        sock.settimeout.assert_called_once_with(0.0)

    def test_close(self) -> None:
        transport, sock = self.make_transport()

        transport.close()

        sock.close.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
