"""Thin HTTP adapter around the pure REST API."""

from __future__ import annotations

import json
import queue
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

from .api import Api
from .openapi import OPENAPI_JSON, SWAGGER_UI_HTML
from .web import INDEX_HTML

MAX_REQUEST_BODY = 1024 * 1024


class ApiRequestHandler(BaseHTTPRequestHandler):
    """Translate HTTP requests into ``Api.handle`` calls."""

    api: Any
    sse_heartbeat: float = 15.0
    protocol_version = "HTTP/1.1"

    def do_GET(self) -> None:
        self._handle("GET")

    def do_POST(self) -> None:
        self._handle("POST")

    def _handle(self, method: str) -> None:
        parsed = urlparse(self.path)
        if method == "GET" and parsed.path in ("/", "/index.html"):
            self._send_body(200, INDEX_HTML.encode("utf-8"), "text/html; charset=utf-8")
            return

        if method == "GET" and parsed.path == "/docs":
            self._send_body(
                200,
                SWAGGER_UI_HTML.encode("utf-8"),
                "text/html; charset=utf-8",
            )
            return

        if method == "GET" and parsed.path == "/openapi.json":
            self._send_body(
                200,
                OPENAPI_JSON.encode("utf-8"),
                "application/json",
            )
            return

        if method == "GET" and parsed.path == "/events":
            self._handle_events(parsed.query)
            return

        try:
            length = int(self.headers.get("Content-Length", "0") or "0")
        except (TypeError, ValueError):
            self._send_json(400, {"error": "invalid Content-Length"})
            return
        if length < 0:
            self._send_json(400, {"error": "invalid Content-Length"})
            return
        if length > MAX_REQUEST_BODY:
            self._send_json(413, {"error": "request body too large"})
            return

        try:
            body = self.rfile.read(length) if length > 0 else b""
        except (OSError, ValueError):
            return

        try:
            response = self.api.handle(
                method,
                self.path,
                dict(self.headers.items()),
                body,
            )
        except Exception:  # noqa: BLE001 - never drop a request without a response
            self._send_json(500, {"error": "internal server error"})
            return

        try:
            self.send_response(response.status)
            self.send_header("Content-Type", response.content_type)
            self.send_header("Content-Length", str(len(response.body)))
            self.end_headers()
            self.wfile.write(response.body)
        except (BrokenPipeError, ConnectionResetError):
            return

    def _handle_events(self, query_string: str) -> None:
        if self.api.event_bus is None:
            self._send_json(503, {"error": "streaming unavailable"})
            return

        query = parse_qs(query_string)
        query_token = query.get("token", [None])[0]
        if not self.api.authorized(dict(self.headers.items()), query_token):
            self._send_json(401, {"error": "unauthorized"})
            return

        subscriber = self.api.event_bus.subscribe()
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.send_header("X-Accel-Buffering", "no")
            self.end_headers()
            self._write_event("snapshot", self.api.snapshot())

            while True:
                try:
                    event = subscriber.get(timeout=self.sse_heartbeat)
                except queue.Empty:
                    self.wfile.write(b": keepalive\n\n")
                    self.wfile.flush()
                    continue

                try:
                    state = self.api.state_dict(str(event.get("kit")))
                except KeyError:
                    continue
                self._write_event("update", state)
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            self.api.event_bus.unsubscribe(subscriber)

    def _write_event(self, event: str, data: object) -> None:
        payload = f"event: {event}\ndata: {json.dumps(data)}\n\n".encode()
        self.wfile.write(payload)
        self.wfile.flush()

    def _send_json(self, status: int, data: object) -> None:
        self._send_body(
            status,
            json.dumps(data).encode("utf-8"),
            "application/json",
        )

    def _send_body(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        """Keep the daemon quiet unless the caller configures logging."""
        del format, args


class ServerBindError(OSError):
    """The HTTP server could not bind to its configured address."""

    def __init__(self, host: str, port: int, error: BaseException) -> None:
        self.host = host
        self.port = port
        self.reason = (
            getattr(error, "strerror", None)
            or getattr(error, "reason", None)
            or str(error)
        )
        super().__init__(getattr(error, "errno", None), self.reason)


def make_server(
    api: Api,
    host: str = "127.0.0.1",
    port: int = 8787,
    *,
    sse_heartbeat: float = 15.0,
) -> ThreadingHTTPServer:
    """Create an HTTP server bound to the given address."""
    handler = type(
        "BoundApiRequestHandler",
        (ApiRequestHandler,),
        {"api": api, "sse_heartbeat": sse_heartbeat},
    )
    try:
        server = ThreadingHTTPServer((host, port), handler)
    except (OSError, OverflowError) as error:
        raise ServerBindError(host, port, error) from error
    server.daemon_threads = True
    return server


def serve(
    api: Api,
    host: str = "127.0.0.1",
    port: int = 8787,
    *,
    sse_heartbeat: float = 15.0,
) -> None:
    """Run the HTTP server until interrupted."""
    server = make_server(api, host, port, sse_heartbeat=sse_heartbeat)
    try:
        server.serve_forever()
    finally:
        server.server_close()
