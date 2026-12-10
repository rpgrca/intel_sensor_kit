"""Thin HTTP adapter around the pure REST API."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from .api import Api


class ApiRequestHandler(BaseHTTPRequestHandler):
    """Translate HTTP requests into ``Api.handle`` calls."""

    api: Any

    def do_GET(self) -> None:
        self._handle("GET")

    def do_POST(self) -> None:
        self._handle("POST")

    def _handle(self, method: str) -> None:
        try:
            length = int(self.headers.get("Content-Length", "0") or "0")
        except ValueError:
            length = 0
        body = self.rfile.read(length) if length > 0 else b""
        response = self.api.handle(
            method,
            self.path,
            dict(self.headers.items()),
            body,
        )
        self.send_response(response.status)
        self.send_header("Content-Type", response.content_type)
        self.send_header("Content-Length", str(len(response.body)))
        self.end_headers()
        self.wfile.write(response.body)

    def log_message(self, format: str, *args: object) -> None:
        """Keep the daemon quiet unless the caller configures logging."""
        del format, args


def make_server(
    api: Api,
    host: str = "127.0.0.1",
    port: int = 8787,
) -> ThreadingHTTPServer:
    """Create an HTTP server bound to the given address."""
    handler = type("BoundApiRequestHandler", (ApiRequestHandler,), {"api": api})
    server = ThreadingHTTPServer((host, port), handler)
    server.daemon_threads = True
    return server


def serve(api: Api, host: str = "127.0.0.1", port: int = 8787) -> None:
    """Run the HTTP server until interrupted."""
    server = make_server(api, host, port)
    try:
        server.serve_forever()
    finally:
        server.server_close()
