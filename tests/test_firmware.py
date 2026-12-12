"""Tests for the firmware/recovery toolkit."""

from __future__ import annotations

import base64
import contextlib
import io
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from intel_sensor_kit import protocol
from intel_sensor_kit.firmware import (
    ToolError,
    analyze_firmware,
    basic_auth_header,
    build_cloud_packet,
    cloud_ip_payload,
    extract_identity,
    main,
    multipart_body,
    parse_catalog,
    parse_cloud_ip,
    upload_firmware,
    validate_firmware,
    version_pairs,
)

CATALOG = """[Files]
FileCount=2
File1=HPA-4911-WEB.bin
File2=HPA-4202-WEB.bin
[FileVersions]
HPA-4911-WEB.bin=HPA-4911,1.0.0.17
HPA-4202-WEB.bin=HPA-4202,1.0.1.0
[ProductFirmware]
HPA-4911=HPA-4911-WEB.bin,1.0.0.17
HPA-4202=HPA-4202-WEB.bin,1.0.1.0
"""

FIRMWARE = b"\x00\x00SM_APPVERSION=HPA-4911,1.0.0.17\x00http://downloads.solidmation.com/\x00"
FIRMWARE += b"54.94.173.66\x00"
FIRMWARE += (
    b"<html><body><form>upload"
    + b"x" * 300
    + b"</form></body></html>\x00"
)


class CatalogTests(unittest.TestCase):
    def test_parse_catalog(self) -> None:
        catalog = parse_catalog(CATALOG)

        self.assertEqual(catalog.version_for("HPA-4911"), "1.0.0.17")
        self.assertEqual(catalog.filename_for("HPA-4911"), "HPA-4911-WEB.bin")
        self.assertIsNone(catalog.version_for("missing"))

    def test_extract_identity(self) -> None:
        identity = extract_identity(FIRMWARE)

        self.assertEqual(identity.model, "HPA-4911")
        self.assertEqual(identity.version, "1.0.0.17")
        self.assertEqual(identity.label, "HPA-4911 1.0.0.17")

    def test_missing_identity_is_not_flashable(self) -> None:
        with self.assertRaises(ToolError):
            validate_firmware(b"not firmware")

    def test_validate_rejects_wrong_model(self) -> None:
        with self.assertRaises(ToolError):
            validate_firmware(FIRMWARE, model="HPA-4202")

        identity = validate_firmware(FIRMWARE)
        self.assertEqual(identity.model, "HPA-4911")


class MultipartTests(unittest.TestCase):
    def test_multipart_contains_upgrade_fields_and_file(self) -> None:
        body = multipart_body(b"\x01\x02firmware", "BOUNDARY")

        self.assertTrue(body.startswith(b"--BOUNDARY\r\n"))
        self.assertIn(b'name="CMD"', body)
        self.assertIn(b"SW_UPLOAD", body)
        self.assertIn(b'name="files"', body)
        self.assertIn(b'filename="ProductFirmware.bin"', body)
        self.assertIn(b"\x01\x02firmware", body)
        self.assertTrue(body.endswith(b"\r\n--BOUNDARY--\r\n"))

    def test_basic_auth(self) -> None:
        header = basic_auth_header("admin", "secret")
        encoded = header.removeprefix("Basic ")

        self.assertEqual(base64.b64decode(encoded), b"admin:secret")


class CloudTests(unittest.TestCase):
    def test_build_cloud_get_packet(self) -> None:
        packet = build_cloud_packet("ac:cf:23:77:e6:5e", 7)

        self.assertEqual(packet[16], protocol.CMD_JOIN)
        self.assertEqual(packet[17], 7)
        self.assertEqual(packet[7:13], bytes.fromhex("accf2377e65e"))

    def test_build_cloud_set_packet_pads_ip(self) -> None:
        packet = build_cloud_packet(
            "ac:cf:23:77:e6:5e", 8, cloud_ip_payload("192.168.100.7")
        )

        self.assertEqual(packet[17], 8)
        self.assertEqual(packet[18:], b"192.168.100.7\x00\x00\x00")

    def test_invalid_cloud_ip_is_rejected(self) -> None:
        with self.assertRaises(ToolError):
            cloud_ip_payload("not-an-ip")

    def test_parse_cloud_response(self) -> None:
        data = bytearray(17)
        data[16] = protocol.CMD_JOIN
        data += bytes([7]) + b"54.94.173.66\x00\x00\x00\x00"

        self.assertEqual(parse_cloud_ip(bytes(data)), "54.94.173.66")
        self.assertIsNone(parse_cloud_ip(bytes(data[:18])))

    def test_parse_cloud_rejects_other_commands(self) -> None:
        data = bytearray(18)
        data[16] = protocol.CMD_POLL
        data[17] = 7

        self.assertIsNone(parse_cloud_ip(bytes(data)))


class AnalyzeTests(unittest.TestCase):
    def test_analyze_firmware(self) -> None:
        report = analyze_firmware(FIRMWARE)

        self.assertEqual(report["model"], "HPA-4911")
        self.assertEqual(report["version"], "1.0.0.17")
        self.assertEqual(report["urls"], ["http://downloads.solidmation.com/"])
        self.assertIn("54.94.173.66", report["ipv4"])
        self.assertGreaterEqual(report["web_pages"], 1)
        self.assertTrue(
            any("upload" in line.lower() for line in report["interesting"])
        )


class UploadTests(unittest.TestCase):
    def test_upload_posts_multipart(self) -> None:
        received: dict[str, object] = {}

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                received["path"] = self.path
                received["content_type"] = self.headers.get("Content-Type", "")
                received["body"] = self.rfile.read(length)
                self.send_response(200)
                self.send_header("Content-Type", "text/plain")
                self.end_headers()
                self.wfile.write(b"success")

            def log_message(self, *args: object) -> None:
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            ok, status, text = upload_firmware(
                "127.0.0.1",
                FIRMWARE,
                port=server.server_port,
                chunk_delay=0,
            )
        finally:
            server.shutdown()
            server.server_close()

        self.assertTrue(ok)
        self.assertEqual(status, 200)
        self.assertIn("success", text)
        self.assertEqual(received["path"], "/data_success.html")
        self.assertIn("multipart/form-data", str(received["content_type"]))
        body = received["body"]
        self.assertIsInstance(body, bytes)
        assert isinstance(body, bytes)
        self.assertIn(b'name="CMD"', body)
        self.assertIn(b"SW_UPLOAD", body)
        self.assertIn(b'name="files"', body)
        self.assertIn(FIRMWARE, body)


class VersionTests(unittest.TestCase):
    def test_version_pairs(self) -> None:
        raw = (
            "HPA-4911,1.0.0.17,HPA-4911-BLE,1.0.0.4,"
            "HPA-4910,1.0.0.7,HPA-4910-BIOS,1.5"
        )

        self.assertEqual(
            version_pairs(raw),
            [
                ("HPA-4911", "1.0.0.17"),
                ("HPA-4911-BLE", "1.0.0.4"),
                ("HPA-4910", "1.0.0.7"),
                ("HPA-4910-BIOS", "1.5"),
            ],
        )
        self.assertEqual(version_pairs(""), [])


class DryRunTests(unittest.TestCase):
    def test_flash_without_yes_does_not_upload(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "HPA-4911-WEB.bin"
            path.write_bytes(FIRMWARE)
            stdout = io.StringIO()
            stderr = io.StringIO()
            with (
                contextlib.redirect_stdout(stdout),
                contextlib.redirect_stderr(stderr),
            ):
                result = main(
                    [
                        "flash",
                        "--host",
                        "127.0.0.1",
                        "--file",
                        str(path),
                    ]
                )

        self.assertEqual(result, 0)
        self.assertIn("Dry run only", stderr.getvalue())
        self.assertIn("HPA-4911 1.0.0.17", stdout.getvalue())


if __name__ == "__main__":
    unittest.main()
