"""Unit tests for the wire protocol.

These tests are deliberately pure: no sockets, no real devices.
"""

from __future__ import annotations

import unittest

from intel_sensor_kit import protocol

DEST = bytes.fromhex("accf2377fbfe")
SOURCE = bytes.fromhex("001122334455")
ZERO_MAC = bytes(6)
BROADCAST_MAC = b"\xff" * 6


class HeaderTests(unittest.TestCase):
    def test_build_header_exact(self) -> None:
        packet = protocol.build_header(DEST, 0x11, protocol.CMD_JOIN)

        self.assertEqual(
            packet,
            bytes.fromhex(
                "00"
                + "000000000000"
                + "accf2377fbfe"
                + "11"
                + "00"
                + "00"
                + "a1"
            ),
        )

    def test_parse_header_roundtrip(self) -> None:
        packet = protocol.build_header(
            DEST,
            0x22,
            protocol.CMD_SET_MODE,
            source_mac=SOURCE,
            source_endpoint=1,
            destination_endpoint=2,
        )

        header = protocol.parse_header(packet)

        self.assertEqual(header.version, 0)
        self.assertEqual(header.source_mac, SOURCE)
        self.assertEqual(header.destination_mac, DEST)
        self.assertEqual(header.sequence, 0x22)
        self.assertEqual(header.source_endpoint, 1)
        self.assertEqual(header.destination_endpoint, 2)
        self.assertEqual(header.command, protocol.CMD_SET_MODE)

    def test_parse_header_rejects_short_packet(self) -> None:
        with self.assertRaises(ValueError):
            protocol.parse_header(b"\x00" * 16)

    def test_parse_mac_accepts_common_formats(self) -> None:
        for text in (
            "aabbccddeeff",
            "aa:bb:cc:dd:ee:ff",
            "aa-bb-cc-dd-ee-ff",
            "aa.bb.cc.dd.ee.ff",
        ):
            with self.subTest(text=text):
                self.assertEqual(protocol.parse_mac(text), bytes.fromhex("aabbccddeeff"))

    def test_parse_mac_rejects_invalid(self) -> None:
        with self.assertRaises(ValueError):
            protocol.parse_mac("not-a-mac")

    def test_format_mac(self) -> None:
        self.assertEqual(
            protocol.format_mac(bytes.fromhex("aabbccddeeff")),
            "aa:bb:cc:dd:ee:ff",
        )

    def test_mac_constants(self) -> None:
        self.assertEqual(protocol.MAC_NONE, ZERO_MAC)
        self.assertEqual(protocol.MAC_BROADCAST, BROADCAST_MAC)


class CommandTests(unittest.TestCase):
    def test_build_ping_exact(self) -> None:
        packet = protocol.build_ping(DEST, 0x22)

        self.assertEqual(
            packet,
            bytes.fromhex(
                "00" + "000000000000" + "accf2377fbfe" + "22" + "00" + "00" + "e0" + "0141"
            ),
        )

    def test_build_poll_exact(self) -> None:
        packet = protocol.build_poll(DEST, 0x33)

        self.assertEqual(
            packet,
            bytes.fromhex(
                "00" + "000000000000" + "accf2377fbfe" + "33" + "00" + "01" + "e4"
            ),
        )

    def test_build_set_mode_exact(self) -> None:
        packet = protocol.build_set_mode(
            DEST,
            0x44,
            mode=protocol.MODE_COOL,
            fan=protocol.FAN_MEDIUM,
            flags=0x10,
            temperature=24.0,
        )

        self.assertEqual(
            packet,
            bytes.fromhex(
                "00"
                + "000000000000"
                + "accf2377fbfe"
                + "44"
                + "00"
                + "01"
                + "61"
                + "01"
                + "02"
                + "10"
                + "6009"
            ),
        )

    def test_build_set_mode_negative_beep_temperature(self) -> None:
        packet = protocol.build_set_mode(
            DEST,
            0x45,
            mode=protocol.MODE_OFF,
            fan=255,
            flags=255,
            temperature=-327.68,
        )

        self.assertTrue(packet.endswith(bytes.fromhex("00ffff0080")))

    def test_build_custom_exact(self) -> None:
        packet = protocol.build_custom(DEST, 0x55, 90, b"\x01")

        self.assertEqual(
            packet,
            bytes.fromhex(
                "00" + "000000000000" + "accf2377fbfe" + "55" + "00" + "00" + "a2" + "5a" + "01"
            ),
        )

    def test_build_join_subscribe_exact(self) -> None:
        packet = protocol.build_join(DEST, 0x66, protocol.JOIN_SUBSCRIBE)

        self.assertEqual(
            packet,
            bytes.fromhex(
                "00" + "000000000000" + "accf2377fbfe" + "66" + "00" + "00" + "a1" + "0c"
            ),
        )


class StatusTests(unittest.TestCase):
    @staticmethod
    def status_packet(
        *,
        mode: int = 0,
        fan: int = 1,
        flags: int = 0x10,
        measured_raw: bytes = bytes.fromhex("7e09"),
        target_raw: bytes = bytes.fromhex("9808"),
        timer_on_raw: bytes = bytes.fromhex("0000"),
        timer_off_raw: bytes = bytes.fromhex("0000"),
        source_mac: bytes = SOURCE,
        sequence: int = 0x91,
    ) -> bytes:
        return (
            protocol.build_header(
                ZERO_MAC,
                sequence,
                protocol.CMD_STATUS,
                source_mac=source_mac,
                source_endpoint=1,
                destination_endpoint=0,
            )
            + bytes([6, mode, fan, flags])
            + measured_raw
            + target_raw
            + timer_on_raw
            + timer_off_raw
        )

    def test_parse_status_exact(self) -> None:
        status = protocol.parse_status(self.status_packet())

        self.assertIsNotNone(status)
        assert status is not None
        self.assertEqual(status.mode, protocol.MODE_OFF)
        self.assertEqual(status.fan, protocol.FAN_LOW)
        self.assertEqual(status.flags, 0x10)
        self.assertAlmostEqual(status.measured_temperature, 24.30)
        self.assertAlmostEqual(status.target_temperature, 22.00)
        self.assertEqual(status.timer_on_minutes, 0)
        self.assertEqual(status.timer_off_minutes, 0)
        self.assertFalse(status.is_on)

    def test_parse_status_running(self) -> None:
        status = protocol.parse_status(
            self.status_packet(
                mode=protocol.MODE_COOL,
                fan=protocol.FAN_MEDIUM,
                flags=0x00,
                measured_raw=bytes.fromhex("640a"),  # 2660 = 26.60 C
                target_raw=bytes.fromhex("6009"),  # 2400 = 24.00 C
            )
        )

        self.assertIsNotNone(status)
        assert status is not None
        self.assertEqual(status.mode, protocol.MODE_COOL)
        self.assertEqual(status.fan, protocol.FAN_MEDIUM)
        self.assertAlmostEqual(status.measured_temperature, 26.60)
        self.assertAlmostEqual(status.target_temperature, 24.00)
        self.assertTrue(status.is_on)

    def test_parse_status_uses_signed_temperatures(self) -> None:
        status = protocol.parse_status(
            self.status_packet(
                measured_raw=(-500).to_bytes(2, "little", signed=True),
                target_raw=(-1000).to_bytes(2, "little", signed=True),
            )
        )

        self.assertIsNotNone(status)
        assert status is not None
        self.assertAlmostEqual(status.measured_temperature, -5.00)
        self.assertAlmostEqual(status.target_temperature, -10.00)

    def test_parse_status_rejects_short_packet(self) -> None:
        self.assertIsNone(protocol.parse_status(self.status_packet()[:-1]))

    def test_parse_status_ignores_other_commands(self) -> None:
        packet = bytearray(self.status_packet())
        packet[16] = protocol.CMD_DEBUG
        self.assertIsNone(protocol.parse_status(bytes(packet)))

    def test_parse_status_ignores_other_status_types(self) -> None:
        packet = bytearray(self.status_packet())
        packet[17] = 1  # light status
        self.assertIsNone(protocol.parse_status(bytes(packet)))


class EnumerationTests(unittest.TestCase):
    TEXT = (
        "HPA-4911,1.0.0.17,HPA-4911-BLE,1.0.0.4,"
        "HPA-4910,1.0.0.7,HPA-4910-BIOS,1.5"
    )

    def test_parse_enumeration(self) -> None:
        packet = (
            protocol.build_header(
                ZERO_MAC,
                0x77,
                protocol.CMD_JOIN,
                source_mac=SOURCE,
            )
            + bytes([protocol.JOIN_ENUMERATE_RESPONSE])
            + self.TEXT.encode("ascii")
        )

        enumeration = protocol.parse_enumeration(packet)

        self.assertIsNotNone(enumeration)
        assert enumeration is not None
        self.assertEqual(enumeration.device_model, "HPA-4911")
        self.assertEqual(enumeration.firmware_version, "1.0.0.17")
        self.assertEqual(enumeration.raw, self.TEXT)

    def test_parse_enumeration_rejects_wrong_subcommand(self) -> None:
        packet = (
            protocol.build_header(
                ZERO_MAC,
                0x77,
                protocol.CMD_JOIN,
                source_mac=SOURCE,
            )
            + bytes([0x99])
            + self.TEXT.encode("ascii")
        )

        self.assertIsNone(protocol.parse_enumeration(packet))

    def test_parse_enumeration_rejects_wrong_command(self) -> None:
        packet = (
            protocol.build_header(
                ZERO_MAC,
                0x77,
                protocol.CMD_STATUS,
                source_mac=SOURCE,
            )
            + bytes([protocol.JOIN_ENUMERATE_RESPONSE])
            + self.TEXT.encode("ascii")
        )

        self.assertIsNone(protocol.parse_enumeration(packet))

    def test_parse_enumeration_rejects_header_only(self) -> None:
        packet = protocol.build_header(
            ZERO_MAC,
            0x77,
            protocol.CMD_JOIN,
            source_mac=SOURCE,
        )

        self.assertIsNone(protocol.parse_enumeration(packet))

    def test_parse_enumeration_without_firmware(self) -> None:
        packet = (
            protocol.build_header(
                ZERO_MAC,
                0x77,
                protocol.CMD_JOIN,
                source_mac=SOURCE,
            )
            + bytes([protocol.JOIN_ENUMERATE_RESPONSE])
            + b"HPA-4911"
        )

        enumeration = protocol.parse_enumeration(packet)

        self.assertIsNotNone(enumeration)
        assert enumeration is not None
        self.assertEqual(enumeration.device_model, "HPA-4911")
        self.assertEqual(enumeration.firmware_version, "")


class IRStatusTests(unittest.TestCase):
    def test_parse_ir_status(self) -> None:
        ir_mac = bytes.fromhex("fe46103e8baa")
        payload = bytes([92, 71, 0x8B, 0x0E]) + bytes(26) + ir_mac
        packet = (
            protocol.build_header(
                ZERO_MAC,
                0x88,
                protocol.CMD_CUSTOM,
                source_mac=SOURCE,
            )
            + payload
        )

        status = protocol.parse_ir_status(packet)

        self.assertIsNotNone(status)
        assert status is not None
        self.assertEqual(status.rssi, 71)
        self.assertEqual(status.battery, 3723)
        self.assertEqual(status.ir_mac, "fe:46:10:3e:8b:aa")
        self.assertTrue(status.present)

    def test_ir_present_detects_missing_unit(self) -> None:
        self.assertFalse(protocol.IRStatus(71, 0, "fe:46:10:3e:8b:aa").present)
        self.assertFalse(protocol.IRStatus(129, 0, "fe:46:10:3e:8b:aa").present)
        self.assertFalse(protocol.IRStatus(0, 3723, "fe:46:10:3e:8b:aa").present)
        self.assertTrue(protocol.IRStatus(1, 3723, "fe:46:10:3e:8b:aa").present)

    def test_parse_codec_notification(self) -> None:
        packet = (
            protocol.build_header(
                ZERO_MAC,
                0x95,
                protocol.CMD_CUSTOM,
                source_mac=SOURCE,
            )
            + bytes([protocol.CUSTOM_CODEC_NOTIFICATION, 60])
        )

        self.assertEqual(protocol.parse_codec_notification(packet), 60)

    def test_parse_codec_notification_rejects_wrong_subcommand(self) -> None:
        packet = (
            protocol.build_header(
                ZERO_MAC,
                0x95,
                protocol.CMD_CUSTOM,
                source_mac=SOURCE,
            )
            + bytes([protocol.CUSTOM_IR_STATUS, 60])
        )

        self.assertIsNone(protocol.parse_codec_notification(packet))
        self.assertIsNone(protocol.parse_codec_notification(b""))

    def test_parse_debug_text(self) -> None:
        packet = (
            protocol.build_header(
                ZERO_MAC,
                0xF5,
                protocol.CMD_DEBUG,
                source_mac=SOURCE,
            )
            + b"LEARN MODE=TRUE\x00"
        )

        self.assertEqual(protocol.parse_debug(packet), "LEARN MODE=TRUE")
        self.assertIsNone(protocol.parse_debug(b""))

    def test_parse_ir_status_rejects_wrong_subcommand(self) -> None:
        payload = bytes([90, 71, 0x8B, 0x0E]) + bytes(26) + bytes(6)
        packet = (
            protocol.build_header(
                ZERO_MAC,
                0x88,
                protocol.CMD_CUSTOM,
                source_mac=SOURCE,
            )
            + payload
        )

        self.assertIsNone(protocol.parse_ir_status(packet))


class ProtocolEdgeCaseTests(unittest.TestCase):
    def test_parse_mac_accepts_bytes(self) -> None:
        self.assertEqual(protocol.parse_mac(SOURCE), SOURCE)

    def test_parse_mac_rejects_wrong_byte_length(self) -> None:
        with self.assertRaises(ValueError):
            protocol.parse_mac(b"\x00" * 5)

    def test_parse_mac_rejects_non_hex(self) -> None:
        with self.assertRaises(ValueError):
            protocol.parse_mac("zzzzzzzzzzzz")

    def test_format_mac_rejects_wrong_length(self) -> None:
        with self.assertRaises(ValueError):
            protocol.format_mac(b"\x00" * 5)

    def test_build_header_rejects_bad_source_mac(self) -> None:
        with self.assertRaisesRegex(ValueError, "source_mac must be 6 bytes"):
            protocol.build_header(DEST, 0, protocol.CMD_PING, source_mac=b"\x00" * 5)

    def test_build_header_rejects_bad_destination_mac(self) -> None:
        with self.assertRaisesRegex(ValueError, "destination_mac must be 6 bytes"):
            protocol.build_header(b"\x00" * 5, 0, protocol.CMD_PING)

    def test_build_header_rejects_out_of_range_command_message(self) -> None:
        with self.assertRaisesRegex(ValueError, "command must be in 0..255"):
            protocol.build_header(DEST, 0, 256)

    def test_build_header_rejects_out_of_range_fields(self) -> None:
        with self.assertRaises(ValueError):
            protocol.build_header(DEST, 256, protocol.CMD_PING)
        with self.assertRaises(ValueError):
            protocol.build_header(DEST, 0, 256)
        with self.assertRaises(ValueError):
            protocol.build_header(DEST, 0, protocol.CMD_PING, version=256)
        with self.assertRaises(ValueError):
            protocol.build_header(DEST, 0, protocol.CMD_PING, source_endpoint=256)
        with self.assertRaises(ValueError):
            protocol.build_header(DEST, 0, protocol.CMD_PING, destination_endpoint=256)

    def test_build_join_rejects_out_of_range_subcommand(self) -> None:
        with self.assertRaises(ValueError):
            protocol.build_join(DEST, 0, 256)

    def test_build_custom_rejects_out_of_range_subcommand(self) -> None:
        with self.assertRaises(ValueError):
            protocol.build_custom(DEST, 0, 256)

    def test_build_set_mode_rejects_out_of_range_temperature(self) -> None:
        with self.assertRaises(ValueError):
            protocol.build_set_mode(
                DEST,
                0,
                mode=protocol.MODE_COOL,
                fan=protocol.FAN_LOW,
                flags=0,
                temperature=400.0,
            )

    def test_build_set_mode_temperature_boundaries(self) -> None:
        for temperature in (-327.68, 327.67):
            with self.subTest(temperature=temperature):
                protocol.build_set_mode(
                    DEST,
                    0,
                    mode=protocol.MODE_COOL,
                    fan=protocol.FAN_LOW,
                    flags=0,
                    temperature=temperature,
                )

        for temperature in (-327.69, 327.68):
            with self.subTest(temperature=temperature), self.assertRaisesRegex(
                ValueError,
                "temperature out of range",
            ):
                protocol.build_set_mode(
                    DEST,
                    0,
                    mode=protocol.MODE_COOL,
                    fan=protocol.FAN_LOW,
                    flags=0,
                    temperature=temperature,
                )

    def test_build_set_mode_rejects_out_of_range_fields(self) -> None:
        for kwargs in (
            {"mode": 256, "fan": 1, "flags": 0},
            {"mode": 1, "fan": 256, "flags": 0},
            {"mode": 1, "fan": 1, "flags": 256},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                protocol.build_set_mode(DEST, 0, temperature=24.0, **kwargs)

    def test_parse_enumeration_rejects_short_packet(self) -> None:
        self.assertIsNone(protocol.parse_enumeration(bytes(17)))

    def test_parse_ir_status_rejects_short_packet(self) -> None:
        self.assertIsNone(protocol.parse_ir_status(bytes(20)))

    def test_parse_ir_status_without_mac(self) -> None:
        packet = (
            protocol.build_header(
                ZERO_MAC,
                0x88,
                protocol.CMD_CUSTOM,
                source_mac=SOURCE,
            )
            + bytes([protocol.CUSTOM_IR_STATUS, 71, 0x8B, 0x0E])
        )

        status = protocol.parse_ir_status(packet)

        self.assertIsNotNone(status)
        assert status is not None
        self.assertEqual(status.rssi, 71)
        self.assertEqual(status.battery, 3723)
        self.assertIsNone(status.ir_mac)

    def test_parse_ir_status_rejects_wrong_command(self) -> None:
        packet = (
            protocol.build_header(
                ZERO_MAC,
                0x88,
                protocol.CMD_PING,
                source_mac=SOURCE,
            )
            + bytes([protocol.CUSTOM_IR_STATUS, 71, 0x8B, 0x0E])
        )

        self.assertIsNone(protocol.parse_ir_status(packet))

    def test_cloud_log_kind(self) -> None:
        debug = (
            protocol.build_header(
                ZERO_MAC,
                1,
                protocol.CMD_DEBUG,
                source_mac=SOURCE,
            )
            + b">> MODE_COOL"
        )
        self.assertEqual(protocol.cloud_log_kind(debug), "debug")

        key = protocol.build_join(SOURCE, 2, protocol.JOIN_KEY_REQUEST)
        self.assertEqual(protocol.cloud_log_kind(key), "key_request")

        time_sync = protocol.build_header(
            ZERO_MAC,
            3,
            protocol.CMD_TIME_SYNC,
            source_mac=SOURCE,
        )
        self.assertEqual(protocol.cloud_log_kind(time_sync), "time_sync")

        status = protocol.build_header(
            ZERO_MAC,
            4,
            protocol.CMD_STATUS,
            source_mac=SOURCE,
        )
        self.assertIsNone(protocol.cloud_log_kind(status))

        keepalive = protocol.build_header(
            ZERO_MAC,
            5,
            protocol.CMD_CLOUD_KEEPALIVE,
            source_mac=SOURCE,
        )
        self.assertIsNone(protocol.cloud_log_kind(keepalive))
        self.assertIsNone(protocol.cloud_log_kind(b"short"))

        # A truncated join packet must not index past the header.
        short_join = protocol.build_header(
            ZERO_MAC,
            6,
            protocol.CMD_JOIN,
            source_mac=SOURCE,
        )
        self.assertIsNone(protocol.cloud_log_kind(short_join))

        # Only cmd 161/sub 9 is a key request; another long packet with
        # payload byte 9 must not be classified as one.
        other_long = protocol.build_header(
            ZERO_MAC,
            7,
            protocol.CMD_STATUS,
            source_mac=SOURCE,
        ) + bytes([protocol.JOIN_KEY_REQUEST])
        self.assertIsNone(protocol.cloud_log_kind(other_long))


if __name__ == "__main__":
    unittest.main()
