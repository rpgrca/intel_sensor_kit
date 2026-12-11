"""Unit tests for the high-level client.

All network I/O goes through a fake transport. These tests never open sockets.
"""

from __future__ import annotations

import unittest
from collections import deque
from collections.abc import Callable
from unittest.mock import MagicMock, patch

from intel_sensor_kit import protocol
from intel_sensor_kit.client import BGHClient, Device, discover

HOST = "192.168.1.50"
MAC = bytes.fromhex("accf2377fbfe")
IR_MAC = "fe:46:10:3e:8b:aa"
ENUM_TEXT = (
    "HPA-4911,1.0.0.17,HPA-4911-BLE,1.0.0.4,"
    "HPA-4910,1.0.0.7,HPA-4910-BIOS,1.5"
)

Response = tuple[bytes, tuple[str, int]]
Responder = Callable[[bytes, tuple[str, int]], list[Response]]


class FakeTransport:
    """Transport double that records writes and replays queued responses."""

    def __init__(self, responder: Responder | None = None) -> None:
        self.responder = responder
        self.sent: list[tuple[bytes, tuple[str, int]]] = []
        self._queue: deque[Response] = deque()
        self.closed = False

    def send(self, data: bytes, address: tuple[str, int]) -> None:
        self.sent.append((data, address))
        if self.responder is not None:
            self._queue.extend(self.responder(data, address))

    def recv(self, timeout: float) -> Response | None:
        del timeout
        return self._queue.popleft() if self._queue else None

    def close(self) -> None:
        self.closed = True


def ack_for(request: bytes) -> bytes:
    """Build the kit's ACK for a request packet."""
    return protocol.build_header(
        destination_mac=request[1:7],
        sequence=request[13],
        command=protocol.CMD_ACK,
        source_mac=request[7:13],
    )


def nak_for(request: bytes) -> bytes:
    """Build the kit's NAK for a request packet."""
    return protocol.build_header(
        destination_mac=request[1:7],
        sequence=request[13],
        command=protocol.CMD_NAK,
        source_mac=request[7:13],
    )


def ack_responder(request: bytes, address: tuple[str, int]) -> list[Response]:
    return [(ack_for(request), address)]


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


def enum_packet(source_mac: bytes, *, sequence: int = 0x77, text: str = ENUM_TEXT) -> bytes:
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


class ClientTests(unittest.TestCase):
    def make_client(
        self,
        responder: Responder | None = None,
        *,
        host: str = HOST,
        mac: bytes = MAC,
    ) -> tuple[BGHClient, FakeTransport]:
        transport = FakeTransport(responder)
        client = BGHClient(host, mac, transport=transport, timeout=0.5)
        return client, transport

    def test_subscribe_sends_join_and_accepts_ack(self) -> None:
        client, transport = self.make_client(ack_responder)

        self.assertTrue(client.subscribe())

        request, address = transport.sent[0]
        self.assertEqual(address, (HOST, 20910))
        self.assertEqual(request[7:13], MAC)
        self.assertEqual(request[16], protocol.CMD_JOIN)
        self.assertEqual(request[17], protocol.JOIN_SUBSCRIBE)

    def test_poll_sends_poll_and_parses_status(self) -> None:
        def responder(request: bytes, address: tuple[str, int]) -> list[Response]:
            return [(status_packet(), address)]

        client, transport = self.make_client(responder)

        status = client.poll()

        self.assertIsNotNone(status)
        assert status is not None
        self.assertEqual(status.mode, protocol.MODE_OFF)
        self.assertEqual(status.fan, protocol.FAN_LOW)
        self.assertEqual(status.flags, 0x10)
        self.assertAlmostEqual(status.measured_temperature, 24.30)
        self.assertAlmostEqual(status.target_temperature, 22.00)

        request, address = transport.sent[0]
        self.assertEqual(address, (HOST, 20910))
        self.assertEqual(request[7:13], MAC)
        self.assertEqual(request[15], 1)
        self.assertEqual(request[16], protocol.CMD_POLL)

    def test_poll_updates_client_state(self) -> None:
        def responder(request: bytes, address: tuple[str, int]) -> list[Response]:
            return [
                (
                    status_packet(
                        mode=protocol.MODE_COOL,
                        fan=protocol.FAN_MEDIUM,
                        flags=0x00,
                        measured=26.60,
                        target=24.00,
                    ),
                    address,
                )
            ]

        client, _ = self.make_client(responder)

        client.poll()

        self.assertEqual(client.current_mode, protocol.MODE_COOL)
        self.assertEqual(client.current_fan, protocol.FAN_MEDIUM)
        self.assertEqual(client.current_flags, 0x00)
        self.assertAlmostEqual(client.current_temperature, 24.00)
        self.assertTrue(client.is_on)

    def test_poll_ignores_status_from_other_host(self) -> None:
        def responder(request: bytes, address: tuple[str, int]) -> list[Response]:
            return [(status_packet(), ("192.168.1.99", 20910))]

        client, _ = self.make_client(responder)

        self.assertIsNone(client.poll())

    def test_poll_ignores_status_from_other_mac(self) -> None:
        def responder(request: bytes, address: tuple[str, int]) -> list[Response]:
            return [(status_packet(source_mac=bytes.fromhex("001122334455")), address)]

        client, _ = self.make_client(responder)

        self.assertIsNone(client.poll())

    def test_set_mode_sends_expected_packet_and_updates_state(self) -> None:
        client, transport = self.make_client()

        self.assertTrue(
            client.set_mode(
                protocol.MODE_COOL,
                fan=protocol.FAN_MEDIUM,
                flags=0x10,
                temperature=24.0,
            )
        )

        request, address = transport.sent[0]
        self.assertEqual(address, (HOST, 20910))
        self.assertEqual(request[7:13], MAC)
        self.assertEqual(request[15], 1)
        self.assertEqual(request[16], protocol.CMD_SET_MODE)
        self.assertEqual(request[17:], bytes.fromhex("0102106009"))
        self.assertEqual(client.current_mode, protocol.MODE_COOL)
        self.assertEqual(client.current_fan, protocol.FAN_MEDIUM)
        self.assertEqual(client.current_flags, 0x10)
        self.assertAlmostEqual(client.current_temperature, 24.0)

    def test_turn_on_keeps_last_fan_flags_and_temperature(self) -> None:
        client, transport = self.make_client()
        client.apply_status(
            protocol.Status(
                mode=protocol.MODE_OFF,
                fan=protocol.FAN_MEDIUM,
                flags=0x10,
                measured_temperature=24.3,
                target_temperature=22.0,
                timer_on_minutes=0,
                timer_off_minutes=0,
            )
        )

        self.assertTrue(client.turn_on())

        request, _ = transport.sent[0]
        self.assertEqual(
            request[17:],
            bytes.fromhex("0102109808"),  # cool, medium, H-swing, 22.00 C
        )

    def test_turn_off_uses_off_mode(self) -> None:
        client, transport = self.make_client()
        client.apply_status(
            protocol.Status(
                mode=protocol.MODE_COOL,
                fan=protocol.FAN_MEDIUM,
                flags=0x10,
                measured_temperature=24.3,
                target_temperature=22.0,
                timer_on_minutes=0,
                timer_off_minutes=0,
            )
        )

        self.assertTrue(client.turn_off())

        request, _ = transport.sent[0]
        self.assertEqual(request[17:], bytes.fromhex("0002109808"))

    def test_set_temperature_uses_hundredths(self) -> None:
        client, transport = self.make_client()
        client.apply_status(
            protocol.Status(
                mode=protocol.MODE_COOL,
                fan=protocol.FAN_LOW,
                flags=0x00,
                measured_temperature=24.3,
                target_temperature=22.0,
                timer_on_minutes=0,
                timer_off_minutes=0,
            )
        )

        self.assertTrue(client.set_temperature(24.5))

        request, _ = transport.sent[0]
        self.assertEqual(request[17:], bytes.fromhex("0101009209"))

    def test_set_fan_keeps_mode_and_temperature(self) -> None:
        client, transport = self.make_client()
        client.apply_status(
            protocol.Status(
                mode=protocol.MODE_COOL,
                fan=protocol.FAN_LOW,
                flags=0x00,
                measured_temperature=24.3,
                target_temperature=22.0,
                timer_on_minutes=0,
                timer_off_minutes=0,
            )
        )

        self.assertTrue(client.set_fan(protocol.FAN_HIGH))

        request, _ = transport.sent[0]
        self.assertEqual(request[17:], bytes.fromhex("0103009808"))

    def test_swing_and_turbo_flags(self) -> None:
        client, transport = self.make_client()
        client.apply_status(
            protocol.Status(
                mode=protocol.MODE_COOL,
                fan=protocol.FAN_LOW,
                flags=0x00,
                measured_temperature=24.3,
                target_temperature=22.0,
                timer_on_minutes=0,
                timer_off_minutes=0,
            )
        )

        self.assertTrue(client.set_swing(horizontal=True))
        self.assertEqual(transport.sent[-1][0][19], 0x10)

        self.assertTrue(client.set_swing(vertical=True))
        self.assertEqual(transport.sent[-1][0][19], 0x30)

        self.assertTrue(client.set_turbo(True))
        self.assertEqual(transport.sent[-1][0][19], 0x38)

        self.assertTrue(client.set_swing(horizontal=False))
        self.assertEqual(transport.sent[-1][0][19], 0x28)

    def test_ir_status(self) -> None:
        def responder(request: bytes, address: tuple[str, int]) -> list[Response]:
            return [(ir_status_packet(), address)]

        client, transport = self.make_client(responder)

        status = client.ir_status()

        self.assertIsNotNone(status)
        assert status is not None
        self.assertEqual(status.rssi, 71)
        self.assertEqual(status.battery, 3723)
        self.assertEqual(status.ir_mac, IR_MAC)

        request, address = transport.sent[0]
        self.assertEqual(address, (HOST, 20910))
        self.assertEqual(request[16], protocol.CMD_CUSTOM)
        self.assertEqual(request[17], protocol.CUSTOM_IR_STATUS)
        self.assertEqual(request[18], 30)

    def test_learn_mode_codec_and_store(self) -> None:
        client, transport = self.make_client(ack_responder)

        self.assertTrue(client.set_learn_mode(True))
        self.assertTrue(client.set_codec(50, 0))
        self.assertTrue(client.calibrate_and_store())
        self.assertTrue(client.set_learn_mode(False))

        packets = [request for request, _ in transport.sent]
        self.assertEqual([packet[16] for packet in packets], [protocol.CMD_CUSTOM] * 4)
        self.assertEqual(packets[0][17:], bytes([protocol.CUSTOM_LEARN_MODE, 1]))
        self.assertEqual(packets[1][17:], bytes([protocol.CUSTOM_SET_CODEC, 50, 0]))
        self.assertEqual(packets[2][17:], bytes([protocol.CUSTOM_CALIBRATE_STORE]))
        self.assertEqual(packets[3][17:], bytes([protocol.CUSTOM_LEARN_MODE, 0]))

    def test_beep_sends_special_frame(self) -> None:
        client, transport = self.make_client()

        self.assertTrue(client.beep())

        request, _ = transport.sent[0]
        self.assertEqual(request[16], protocol.CMD_SET_MODE)
        self.assertEqual(request[17:], bytes.fromhex("00ffff0080"))

    def test_close_closes_transport(self) -> None:
        client, transport = self.make_client()

        client.close()

        self.assertTrue(transport.closed)


class ClientEdgeCaseTests(unittest.TestCase):
    def make_client(
        self,
        responder: Responder | None = None,
    ) -> tuple[BGHClient, FakeTransport]:
        transport = FakeTransport(responder)
        client = BGHClient(HOST, MAC, transport=transport, timeout=0.5)
        return client, transport

    def test_default_state_properties(self) -> None:
        client, _ = self.make_client()

        self.assertIsNone(client.current_status)
        self.assertEqual(client.current_mode, protocol.MODE_OFF)
        self.assertEqual(client.current_fan, protocol.FAN_LOW)
        self.assertEqual(client.current_flags, 0)
        self.assertEqual(client.current_temperature, 24.0)
        self.assertEqual(client.target_temperature, 24.0)
        self.assertIsNone(client.measured_temperature)
        self.assertFalse(client.is_on)

        status = protocol.Status(
            mode=protocol.MODE_COOL,
            fan=protocol.FAN_MEDIUM,
            flags=0x10,
            measured_temperature=24.3,
            target_temperature=22.0,
            timer_on_minutes=0,
            timer_off_minutes=0,
        )
        client.apply_status(status)

        self.assertIs(client.current_status, status)
        self.assertAlmostEqual(client.measured_temperature, 24.3)
        self.assertTrue(client.is_on)

    def test_sequence_source_is_used(self) -> None:
        sequences = iter([0x11, 0x12])
        transport = FakeTransport()
        client = BGHClient(
            HOST,
            MAC,
            transport=transport,
            sequence_source=lambda: next(sequences),
        )

        client.set_mode(protocol.MODE_COOL)
        client.set_mode(protocol.MODE_OFF)

        self.assertEqual(transport.sent[0][0][13], 0x11)
        self.assertEqual(transport.sent[1][0][13], 0x12)

    def test_subscribe_returns_false_on_nak(self) -> None:
        def responder(request: bytes, address: tuple[str, int]) -> list[Response]:
            return [(nak_for(request), address)]

        client, _ = self.make_client(responder)

        self.assertFalse(client.subscribe())

    def test_subscribe_returns_false_on_timeout(self) -> None:
        client, _ = self.make_client()

        self.assertFalse(client.subscribe())

    def test_subscribe_skips_unrelated_packets(self) -> None:
        def responder(request: bytes, address: tuple[str, int]) -> list[Response]:
            ack = ack_for(request)
            wrong_sequence = protocol.build_header(
                destination_mac=request[1:7],
                sequence=(request[13] + 1) % 256,
                command=protocol.CMD_ACK,
                source_mac=request[7:13],
            )
            return [
                (b"\x00", address),
                (ack, ("192.168.1.99", 20910)),
                (wrong_sequence, address),
                (ack, address),
            ]

        client, _ = self.make_client(responder)

        self.assertTrue(client.subscribe())

    def test_poll_skips_non_status_packets(self) -> None:
        def responder(request: bytes, address: tuple[str, int]) -> list[Response]:
            return [
                (b"\x00", address),
                (status_packet(source_mac=bytes.fromhex("001122334455")), address),
                (ack_for(request), address),
                (status_packet(), address),
            ]

        client, _ = self.make_client(responder)

        status = client.poll()

        self.assertIsNotNone(status)

    def test_ir_status_returns_none_on_timeout(self) -> None:
        client, _ = self.make_client()

        self.assertIsNone(client.ir_status())

    def test_set_learn_mode_returns_false_on_nak(self) -> None:
        def responder(request: bytes, address: tuple[str, int]) -> list[Response]:
            return [(nak_for(request), address)]

        client, _ = self.make_client(responder)

        self.assertFalse(client.set_learn_mode(True))

    def test_swing_vertical_off_and_turbo_off(self) -> None:
        client, transport = self.make_client()
        client.apply_status(
            protocol.Status(
                mode=protocol.MODE_COOL,
                fan=protocol.FAN_LOW,
                flags=0x38,
                measured_temperature=24.3,
                target_temperature=22.0,
                timer_on_minutes=0,
                timer_off_minutes=0,
            )
        )

        self.assertTrue(client.set_swing(vertical=False))
        self.assertEqual(transport.sent[-1][0][19], 0x18)

        self.assertTrue(client.set_turbo(False))
        self.assertEqual(transport.sent[-1][0][19], 0x10)


class DiscoveryTests(unittest.TestCase):
    def test_discover_returns_devices(self) -> None:
        hosts = ["192.168.1.50", "192.168.1.51"]
        macs = {
            "192.168.1.50": bytes.fromhex("accf2377fbfe"),
            "192.168.1.51": bytes.fromhex("accf2377e65e"),
        }

        def responder(request: bytes, address: tuple[str, int]) -> list[Response]:
            host = address[0]
            return [(enum_packet(macs[host]), (host, 20910))]

        transport = FakeTransport(responder)
        devices = discover(hosts, transport=transport, timeout=0.5)

        self.assertEqual([device.host for device in devices], hosts)
        self.assertEqual([device.mac for device in devices], [macs[host] for host in hosts])
        self.assertTrue(all(device.model == "HPA-4911" for device in devices))
        self.assertTrue(all(device.firmware == "1.0.0.17" for device in devices))
        self.assertEqual(len(transport.sent), 2)
        for request, address in transport.sent:
            self.assertEqual(request[7:13], protocol.MAC_BROADCAST)
            self.assertEqual(request[16], protocol.CMD_JOIN)
            self.assertEqual(request[17], protocol.JOIN_ENUMERATE_ALL)
            self.assertEqual(address[1], 20910)

    def test_device_dataclass(self) -> None:
        device = Device(
            host="192.168.1.50",
            mac=MAC,
            model="HPA-4911",
            firmware="1.0.0.17",
        )
        self.assertEqual(device.host, "192.168.1.50")
        self.assertEqual(device.mac, MAC)


    def test_discover_empty_hosts_returns_empty(self) -> None:
        self.assertEqual(discover([]), [])

    def test_discover_ignores_unknown_hosts_duplicates_and_non_enum(self) -> None:
        hosts = ["192.168.1.50", "192.168.1.51"]
        macs = {
            "192.168.1.50": bytes.fromhex("accf2377fbfe"),
            "192.168.1.51": bytes.fromhex("accf2377e65e"),
        }

        def responder(request: bytes, address: tuple[str, int]) -> list[Response]:
            host = address[0]
            good = enum_packet(macs[host])
            return [
                (status_packet(), (host, 20910)),
                (good, (host, 20910)),
                (good, (host, 20910)),
                (enum_packet(macs[host]), ("192.168.1.99", 20910)),
            ]

        transport = FakeTransport(responder)
        devices = discover(hosts, transport=transport, timeout=0.5)

        self.assertEqual([device.host for device in devices], hosts)

    def test_discover_timeout_returns_empty(self) -> None:
        transport = FakeTransport()
        self.assertEqual(discover(["192.168.1.50"], transport=transport, timeout=0.01), [])

    def test_discover_closes_own_transport(self) -> None:
        with patch("intel_sensor_kit.client.UdpTransport") as factory:
            transport = MagicMock()
            transport.recv.return_value = None
            factory.return_value = transport

            devices = discover(["192.168.1.50"], timeout=0.01)

        self.assertEqual(devices, [])
        transport.close.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
