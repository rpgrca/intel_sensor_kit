"""Golden tests for the HF-LPB100 AT interface.

The fixture in ``tests/golden/hf_lpb100_at.json`` records sanitized
command/reply pairs captured from a real HPA-4911. Replay it through
``GoldenAtTransport`` to test parsing and API behavior without hardware, and
use the same fixture to compare a future/custom firmware build.
"""

from __future__ import annotations

import json
import socket
import threading
import unittest
from pathlib import Path

from intel_sensor_kit.at import (
    AtRequestError,
    AtTimeout,
    GoldenAtTransport,
    UdpAtTransport,
    build_wire,
    is_sensitive_command,
    load_golden,
    normalize_at_text,
    parse_discovery,
    parse_wmode,
    parse_wscan,
    parse_wslk,
    redact_at_command,
    redact_at_text,
)

GOLDEN = Path(__file__).parent / "golden" / "hf_lpb100_at.json"


class GoldenReplayTests(unittest.TestCase):
    def setUp(self) -> None:
        self.data = load_golden(GOLDEN)
        self.golden = GoldenAtTransport.from_path(GOLDEN)

    def test_fixture_is_sanitized(self) -> None:
        for exchange in self.data["exchanges"]:
            for reply in exchange.get("replies", []):
                self.assertNotRegex(reply, r"\b[0-9A-Fa-f]{12}\b")
                if "WPA2PSK,AES," in reply:
                    self.assertIn("<KEY>", reply)
            text = exchange.get("reply_text", "")
            self.assertNotRegex(text, r"\b[0-9A-Fa-f]{12}\b")
        serialized = json.dumps(self.data)
        self.assertNotIn("+ok=admin,", serialized)

    def test_wmode_variants_and_handshake(self) -> None:
        reply = self.golden.exchange("AT+WMODE")

        self.assertEqual(reply.wire, "AT+WMODE\r")
        self.assertEqual(reply.text, "+ok=STA")
        self.assertEqual(
            [item.text for item in reply.handshake],
            ["+ERR=-1"],
        )
        self.assertEqual(parse_wmode(reply.text), "STA")

        ap = self.golden.exchange("AT+WMODE", variant="AP")
        self.assertEqual(ap.text, "+ok=AP")
        self.assertEqual(parse_wmode(ap.text), "AP")

    def test_handshake_reply_is_not_the_command_reply(self) -> None:
        reply = self.golden.exchange("AT+WMODE")

        self.assertEqual(reply.handshake[0].text, "+ERR=-1")
        self.assertEqual(reply.text, "+ok=STA")
        self.assertNotIn("+ERR", reply.text)

    def test_at_h_collects_many_datagrams(self) -> None:
        reply = self.golden.exchange("AT+H")

        self.assertGreater(len(reply.replies), 50)
        self.assertIn("AT+WMODE", reply.text)
        self.assertIn("AT+WSCAN", reply.text)
        self.assertTrue(reply.text.rstrip().endswith("+ok"))

    def test_parse_wscan_sample(self) -> None:
        networks = parse_wscan(self.golden.exchange("AT+WSCAN").text)

        self.assertGreaterEqual(len(networks), 3)
        self.assertEqual(networks[-1].security, "WPA2PSK/AES")
        self.assertEqual(networks[-1].rssi, 96)

    def test_ping_timeout(self) -> None:
        with self.assertRaises(AtTimeout):
            self.golden.exchange("AT+PING=54.94.173.66")

    def test_unknown_exchange_is_rejected(self) -> None:
        with self.assertRaises(AtRequestError):
            self.golden.exchange("AT+NOT-A-REAL-COMMAND")


class ParserTests(unittest.TestCase):
    def test_build_wire(self) -> None:
        self.assertEqual(build_wire("AT+WMODE"), "AT+WMODE\r")
        self.assertEqual(build_wire("AT+WMODE", "CRLF"), "AT+WMODE\r\n")
        self.assertEqual(build_wire("AT+WMODE", "NONE"), "AT+WMODE")
        self.assertEqual(build_wire("HF-A11ASSISTHREAD"), "HF-A11ASSISTHREAD")
        self.assertEqual(build_wire("+ok"), "+ok")
        with self.assertRaises(AtRequestError):
            build_wire("")
        with self.assertRaises(AtRequestError):
            build_wire("AT+A\nB")
        with self.assertRaises(AtRequestError):
            build_wire("AT+WMODE", "LF")

    def test_parse_discovery(self) -> None:
        discovery = parse_discovery(
            "10.10.100.254,AABBCCDDEEFF,HPA-4911",
        )

        self.assertIsNotNone(discovery)
        assert discovery is not None
        self.assertEqual(discovery.ip, "10.10.100.254")
        self.assertEqual(discovery.mac, "AABBCCDDEEFF")
        self.assertEqual(discovery.model, "HPA-4911")
        self.assertIsNone(parse_discovery("not a discovery line"))

    def test_parse_wslk(self) -> None:
        link = parse_wslk("+ok=MyWiFi(AA:BB:CC:DD:EE:FF)")

        self.assertIsNotNone(link)
        assert link is not None
        self.assertEqual(link.ssid, "MyWiFi")
        self.assertEqual(link.bssid, "AA:BB:CC:DD:EE:FF")
        self.assertIsNone(parse_wslk("+ok=Disconnected"))

    def test_normalize_dynamic_fields(self) -> None:
        normalizers = load_golden(GOLDEN)["normalizers"]
        text = normalize_at_text(
            "+ok=DHCP,192.168.100.10,255.255.255.0,192.168.100.1",
            normalizers,
        )

        self.assertEqual(
            text,
            "+ok=DHCP,<IP>,<IP>,<IP>",
        )

    def test_redaction(self) -> None:
        self.assertEqual(
            redact_at_text("AT+WSKEY", "+ok=WPA2PSK,AES,secret"),
            "+ok=WPA2PSK,AES,<redacted>",
        )
        self.assertEqual(
            redact_at_text("AT+WEBU", "+ok=admin,secret"),
            "+ok=<redacted>",
        )
        self.assertEqual(
            redact_at_command("AT+WSKEY=WPA2PSK,AES,secret"),
            "AT+WSKEY=WPA2PSK,AES,<redacted>",
        )
        self.assertEqual(
            redact_at_command("AT+WEBU=admin,secret"),
            "AT+WEBU=<redacted>",
        )
        self.assertTrue(is_sensitive_command("AT+WSKEY"))
        self.assertTrue(is_sensitive_command("AT+WEBU"))
        self.assertFalse(is_sensitive_command("AT+WMODE"))


class UdpTransportTests(unittest.TestCase):
    def test_discovery_handshake_and_command_on_one_socket(self) -> None:
        server = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        server.bind(("127.0.0.1", 0))
        server.settimeout(3.0)
        port = server.getsockname()[1]
        seen: list[bytes] = []

        def serve() -> None:
            while len(seen) < 3:
                try:
                    data, address = server.recvfrom(2048)
                except TimeoutError:
                    break
                seen.append(data)
                if data == b"HF-A11ASSISTHREAD":
                    reply = b"127.0.0.1,AABBCCDDEEFF,HPA-4911"
                elif data == b"+ok":
                    reply = b"+ERR=-1\r\n\r\n"
                else:
                    reply = b"+ok=STA\r\n\r\n"
                server.sendto(reply, address)

        thread = threading.Thread(target=serve, daemon=True)
        thread.start()
        try:
            client = UdpAtTransport(
                "127.0.0.1",
                port=port,
                handshake_timeout=0.3,
                quiet_window=0.1,
            )
            reply = client.exchange("AT+WMODE", timeout=1.0)

            self.assertEqual(reply.text, "+ok=STA")
            self.assertEqual(
                [item.text for item in reply.handshake],
                ["+ERR=-1"],
            )
            self.assertEqual(
                seen,
                [b"HF-A11ASSISTHREAD", b"+ok", b"AT+WMODE\r"],
            )
        finally:
            thread.join(3.0)
            server.close()


if __name__ == "__main__":
    unittest.main()
