"""Integration tests for the thin HTTP server wrapper (loopback only)."""

from __future__ import annotations

import errno
import http.client
import json
import threading
import unittest

from intel_sensor_kit import protocol
from intel_sensor_kit.agent import KitConfig, KitState
from intel_sensor_kit.api import Api, ApiResponse
from intel_sensor_kit.events import EventBus
from intel_sensor_kit.server import MAX_REQUEST_BODY, ServerBindError, make_server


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

    def test_make_server_reports_address_in_use(self) -> None:
        with self.assertRaises(ServerBindError) as caught:
            make_server(self.api, self.host, self.port)

        error = caught.exception
        self.assertEqual(error.host, self.host)
        self.assertEqual(error.port, self.port)
        self.assertEqual(error.errno, errno.EADDRINUSE)
        self.assertIn("in use", error.reason.lower())

    def test_make_server_reports_invalid_port(self) -> None:
        with self.assertRaises(ServerBindError) as caught:
            make_server(self.api, "127.0.0.1", 70000)

        error = caught.exception
        self.assertEqual(error.port, 70000)
        self.assertIn("port", error.reason.lower())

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

    def test_index_page(self) -> None:
        status, body = self.request("GET", "/")

        self.assertEqual(status, 200)
        self.assertIn(b"<html", body.lower())
        self.assertIn(b"localStorage", body)
        self.assertIn(b"API token", body)
        self.assertIn(b'data-action="report"', body)
        self.assertIn(b'data-action="resync"', body)
        self.assertIn(b'data-action="logs"', body)
        self.assertIn(b'data-action="setup"', body)
        self.assertIn(b"IR unit setup", body)
        self.assertIn(b"Cloud logs", body)
        self.assertIn(b'id="logs-body"', body)
        self.assertIn(b"learning mode", body.lower())
        self.assertIn(b"Do not use the remote", body)
        self.assertIn(b"battery missing", body)
        self.assertIn(b"autoRefresh", body)

    def test_index_html_alias(self) -> None:
        status, body = self.request("GET", "/index.html")

        self.assertEqual(status, 200)
        self.assertIn(b"<html", body.lower())

    def test_response_headers(self) -> None:
        connection = http.client.HTTPConnection(self.host, self.port, timeout=2)
        try:
            connection.request("GET", "/health")
            response = connection.getresponse()
            body = response.read()
            self.assertEqual(response.getheader("Content-Type"), "application/json")
            self.assertEqual(
                response.getheader("Content-Length"),
                str(len(body)),
            )
        finally:
            connection.close()

    def raw_request(
        self,
        method: str,
        path: str,
        headers: dict[str, str],
    ) -> tuple[int, bytes]:
        connection = http.client.HTTPConnection(self.host, self.port, timeout=2)
        try:
            connection.putrequest(method, path)
            for key, value in headers.items():
                connection.putheader(key, value)
            connection.endheaders()
            response = connection.getresponse()
            return response.status, response.read()
        finally:
            connection.close()

    def test_rejects_invalid_content_length(self) -> None:
        status, body = self.raw_request(
            "POST",
            "/kits",
            {"Content-Length": "not-a-number"},
        )

        self.assertEqual(status, 400)
        self.assertEqual(json.loads(body)["error"], "invalid Content-Length")

    def test_rejects_negative_content_length(self) -> None:
        status, body = self.raw_request(
            "POST",
            "/kits",
            {"Content-Length": "-1"},
        )

        self.assertEqual(status, 400)
        self.assertEqual(json.loads(body)["error"], "invalid Content-Length")

    def test_rejects_oversized_request_body(self) -> None:
        status, body = self.raw_request(
            "POST",
            "/kits",
            {"Content-Length": str(MAX_REQUEST_BODY + 1)},
        )

        self.assertEqual(status, 413)
        self.assertEqual(json.loads(body)["error"], "request body too large")

    def test_api_exception_returns_500(self) -> None:
        def explode(*args: object, **kwargs: object) -> ApiResponse:
            del args, kwargs
            raise RuntimeError("boom")

        self.api.handle = explode  # type: ignore[method-assign]

        status, body = self.request("GET", "/health")

        self.assertEqual(status, 500)
        self.assertEqual(json.loads(body)["error"], "internal server error")

    def test_openapi_json(self) -> None:
        status, body = self.request("GET", "/openapi.json")

        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertTrue(data["openapi"].startswith("3."))
        self.assertIn("/kits", data["paths"])

    def test_swagger_ui_page(self) -> None:
        status, body = self.request("GET", "/docs")

        self.assertEqual(status, 200)
        self.assertIn(b"swagger-ui", body)
        self.assertIn(b"/openapi.json", body)


class SseAgent:
    def __init__(self) -> None:
        self.states = {
            "office": KitState(
                config=KitConfig(
                    name="office",
                    host="192.168.1.50",
                    mac=bytes.fromhex("accf2377fbfe"),
                ),
                status=protocol.Status(
                    mode=protocol.MODE_COOL,
                    fan=protocol.FAN_MEDIUM,
                    flags=0x00,
                    measured_temperature=24.3,
                    target_temperature=24.0,
                    timer_on_minutes=0,
                    timer_off_minutes=0,
                ),
                online=True,
                model="HPA-4911",
                firmware="1.0.0.17",
            )
        }


class SseHistory:
    def recent(self, kit: str | None = None, limit: int = 100):
        del kit, limit
        return []


class SseServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.bus = EventBus()
        self.agent = SseAgent()
        self.api = Api(
            self.agent,  # type: ignore[arg-type]
            SseHistory(),  # type: ignore[arg-type]
            token="secret",
            event_bus=self.bus,
        )
        self.server = make_server(
            self.api,
            "127.0.0.1",
            0,
            sse_heartbeat=0.05,
        )
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.host, self.port = self.server.server_address
        self.addCleanup(self.stop)

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def open_events(
        self,
        path: str,
        headers: dict[str, str] | None = None,
    ) -> tuple[http.client.HTTPConnection, http.client.HTTPResponse]:
        connection = http.client.HTTPConnection(self.host, self.port, timeout=2)
        connection.request("GET", path, headers=headers or {})
        response = connection.getresponse()
        return connection, response

    def read_event(self, response: http.client.HTTPResponse) -> tuple[str, object]:
        event_line = response.readline().decode("utf-8").strip()
        data_line = response.readline().decode("utf-8").strip()
        blank = response.readline().decode("utf-8").strip()
        self.assertTrue(event_line.startswith("event: "), event_line)
        self.assertTrue(data_line.startswith("data: "), data_line)
        self.assertEqual(blank, "")
        return event_line[7:], json.loads(data_line[6:])

    def test_sse_snapshot_and_update(self) -> None:
        connection, response = self.open_events("/events?token=secret")
        try:
            self.assertEqual(response.status, 200)
            self.assertEqual(response.getheader("Content-Type"), "text/event-stream")

            event, data = self.read_event(response)
            self.assertEqual(event, "snapshot")
            self.assertEqual(data["kits"][0]["name"], "office")  # type: ignore[index]

            self.agent.states["office"].status = protocol.Status(
                mode=protocol.MODE_OFF,
                fan=protocol.FAN_LOW,
                flags=0x00,
                measured_temperature=24.3,
                target_temperature=24.0,
                timer_on_minutes=0,
                timer_off_minutes=0,
            )
            self.bus.publish({"type": "update", "kit": "office"})

            event, data = self.read_event(response)
            self.assertEqual(event, "update")
            self.assertEqual(data["status"]["mode"], "off")  # type: ignore[index]
        finally:
            connection.close()

    def test_query_token_through_server(self) -> None:
        connection = http.client.HTTPConnection(self.host, self.port, timeout=2)
        try:
            connection.request("GET", "/kits?token=secret")
            response = connection.getresponse()
            self.assertEqual(response.status, 200)
            data = json.loads(response.read())
            self.assertEqual(data["kits"][0]["name"], "office")
        finally:
            connection.close()

    def test_sse_requires_auth(self) -> None:
        connection, response = self.open_events("/events")
        try:
            self.assertEqual(response.status, 401)
            body = json.loads(response.read())
            self.assertEqual(body["error"], "unauthorized")
        finally:
            connection.close()

    def test_sse_accepts_header_authorization(self) -> None:
        connection, response = self.open_events(
            "/events",
            {"Authorization": "Bearer secret"},
        )
        try:
            self.assertEqual(response.status, 200)
            event, data = self.read_event(response)
            self.assertEqual(event, "snapshot")
            self.assertEqual(data["kits"][0]["name"], "office")  # type: ignore[index]
        finally:
            connection.close()

    def test_sse_without_event_bus(self) -> None:
        api = Api(self.agent, SseHistory(), token="secret", event_bus=None)  # type: ignore[arg-type]
        server = make_server(api, "127.0.0.1", 0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        host, port = server.server_address
        connection = http.client.HTTPConnection(host, port, timeout=2)
        try:
            connection.request("GET", "/events?token=secret")
            response = connection.getresponse()
            self.assertEqual(response.status, 503)
            body = json.loads(response.read())
            self.assertEqual(body["error"], "streaming unavailable")
        finally:
            connection.close()
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)


if __name__ == "__main__":
    unittest.main()
