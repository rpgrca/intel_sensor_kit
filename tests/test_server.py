"""Integration tests for the thin HTTP server wrapper (loopback only)."""

from __future__ import annotations

import http.client
import threading
import unittest

from intel_sensor_kit.api import ApiResponse
from intel_sensor_kit.server import make_server


class StubApi:
    def __init__(self) -> None:
        self.requests: list[tuple[str, str, dict[str, str], bytes]] = []
        self.response = ApiResponse(200, b'{"ok": true}')

    def handle(
        self,
        method: str,
        path: str,
        headers: dict[str, str] | None = None,
        body: bytes = b"",
    ) -> ApiResponse:
        self.requests.append((method, path, dict(headers or {}), body))
        return self.response


class ServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.api = StubApi()
        self.server = make_server(self.api, "127.0.0.1", 0)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.host, self.port = self.server.server_address
        self.addCleanup(self.stop)

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def request(
        self,
        method: str,
        path: str,
        *,
        body: bytes | None = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, bytes]:
        connection = http.client.HTTPConnection(self.host, self.port, timeout=2)
        try:
            connection.request(method, path, body=body, headers=headers or {})
            response = connection.getresponse()
            return response.status, response.read()
        finally:
            connection.close()

    def test_get_request(self) -> None:
        status, body = self.request("GET", "/health")

        self.assertEqual(status, 200)
        self.assertEqual(body, b'{"ok": true}')
        method, path, headers, request_body = self.api.requests[-1]
        self.assertEqual(method, "GET")
        self.assertEqual(path, "/health")
        self.assertEqual(request_body, b"")
        self.assertIsInstance(headers, dict)

    def test_post_request_passes_body_and_headers(self) -> None:
        status, body = self.request(
            "POST",
            "/kits/office/on",
            body=b'{"x": 1}',
            headers={"Content-Type": "application/json", "X-Test": "1"},
        )

        self.assertEqual(status, 200)
        self.assertEqual(body, b'{"ok": true}')
        method, path, headers, request_body = self.api.requests[-1]
        self.assertEqual(method, "POST")
        self.assertEqual(path, "/kits/office/on")
        self.assertEqual(request_body, b'{"x": 1}')
        self.assertEqual(headers.get("X-Test"), "1")

    def test_custom_response_status_and_body(self) -> None:
        self.api.response = ApiResponse(404, b'{"error": "not found"}')

        status, body = self.request("GET", "/missing")

        self.assertEqual(status, 404)
        self.assertEqual(body, b'{"error": "not found"}')


if __name__ == "__main__":
    unittest.main()
