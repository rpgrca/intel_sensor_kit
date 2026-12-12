"""Firmware and recovery tools for HPA-4911 / HF-LPB100 bases.

The daemon deliberately stays out of firmware work. This module is a separate,
explicit toolkit for the risky operations: reading the module's web page,
resetting its web login, checking/downloading Solidmation firmware, flashing a
base, redirecting the cloud notification IP, and analysing a firmware image.

Nothing here runs automatically. Flashing and configuration changes require an
explicit ``--yes``. The default for every mutating command is a dry run.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import http.client
import ipaddress
import json
import re
import select
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import protocol
from .at import AtError, AtTimeout, UdpAtTransport, auto_collect

CATALOG_URL = "http://downloads.solidmation.com/FirmwareCatalog.txt"
ZIP_URL = "http://downloads.solidmation.com/Firmware.SmartControl.zip"
FIRMWARE_BASE_URL = "http://downloads.solidmation.com/"
DEFAULT_MODEL = "HPA-4911"
DEFAULT_AP_HOST = "10.10.100.100"
DEFAULT_AP_SSID = "HF-LPB100-AP"
DEFAULT_AP_PASSWORD = "12345678"
DEFAULT_HTTP_PORT = 80
DEFAULT_AT_PORT = 48899
DEFAULT_FIRMWARE_PORT = 20910
DEFAULT_STATUS_PORT = 20911
CLOUD_GET_SUBCOMMAND = 7
CLOUD_SET_SUBCOMMAND = 8
WEB_PATH = "/iweb.html"
UPLOAD_PATH = "/data_success.html"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; WOW64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/47.0.2526.106 Safari/537.36"
)
MULTIPART_FILENAME = "ProductFirmware.bin"
INTERESTING_TERMS = (
    "firmware",
    "cloud",
    "solidmation",
    "bgh",
    "upload",
    "iweb",
    "data_success",
    "webu",
    "password",
    "admin",
    "http://",
    "https://",
    "ota",
    "upgrade",
    "smartcontrol",
    "54.94.173.66",
)


class ToolError(RuntimeError):
    """A user-facing error that should not print a traceback."""


@dataclass(frozen=True)
class FirmwareIdentity:
    """Model and version extracted from an official firmware image."""

    model: str | None
    version: str | None

    @property
    def label(self) -> str:
        if self.model and self.version:
            return f"{self.model} {self.version}"
        return self.model or self.version or "unknown"


@dataclass(frozen=True)
class Catalog:
    """Parsed Solidmation firmware catalog."""

    files: dict[str, str]
    versions: dict[str, str]
    products: dict[str, str]

    def version_for(self, model: str) -> str | None:
        value = self.products.get(model)
        if value is None:
            return None
        parts = value.split(",", 1)
        return parts[1] if len(parts) > 1 else None

    def filename_for(self, model: str) -> str | None:
        value = self.products.get(model)
        if value is None:
            return None
        return value.split(",", 1)[0]


def parse_catalog(text: str) -> Catalog:
    """Parse the INI-like firmware catalog from Solidmation."""
    sections: dict[str, dict[str, str]] = {}
    section: dict[str, str] | None = None
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith(("#", ";")):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = sections.setdefault(line[1:-1], {})
            continue
        if section is None or "=" not in line:
            continue
        key, value = line.split("=", 1)
        section[key.strip()] = value.strip()
    return Catalog(
        files=sections.get("Files", {}),
        versions=sections.get("FileVersions", {}),
        products=sections.get("ProductFirmware", {}),
    )


def extract_identity(data: bytes) -> FirmwareIdentity:
    """Extract ``SM_APPVERSION=<model>,<version>`` from a firmware image."""
    match = re.search(rb"SM_APPVERSION=([^,\x00\r\n]+),([^\x00\r\n]+)", data)
    if not match:
        return FirmwareIdentity(None, None)
    return FirmwareIdentity(
        match.group(1).decode("ascii", errors="replace").strip(),
        match.group(2).decode("ascii", errors="replace").strip(),
    )


def find_urls(data: bytes) -> list[str]:
    """Return unique HTTP(S) URLs embedded in a firmware image."""
    text = data.decode("latin-1")
    values = re.findall(r"https?://[^\s\"'<>\x00]+", text)
    return sorted(set(values))


def find_ipv4s(data: bytes) -> list[str]:
    """Return unique IPv4 addresses embedded in a firmware image."""
    text = data.decode("latin-1")
    values = re.findall(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])", text)
    valid: set[str] = set()
    for value in values:
        try:
            valid.add(str(ipaddress.IPv4Address(value)))
        except ipaddress.AddressValueError:
            continue
    return sorted(valid)


def find_strings(data: bytes, minimum: int = 4) -> list[str]:
    """Return printable ASCII strings from a firmware image."""
    pattern = rb"[\x09\x0a\x0d\x20-\x7e]{" + str(minimum).encode() + rb",}"
    return [
        match.group(0).decode("ascii", errors="replace")
        for match in re.finditer(pattern, data)
    ]


def extract_web_pages(data: bytes, minimum: int = 200) -> list[str]:
    """Extract likely embedded HTML pages from a firmware image."""
    pages: set[str] = set()
    pattern = rb"[\x09\x0a\x0d\x20-\x7e]{" + str(minimum).encode() + rb",}"
    for match in re.finditer(pattern, data):
        text = match.group(0).decode("latin-1", errors="replace")
        lowered = text.lower()
        if "<html" in lowered or "<!doctype html" in lowered or "<form" in lowered:
            pages.add(text)
    return sorted(pages, key=len, reverse=True)


def analyze_firmware(data: bytes) -> dict[str, Any]:
    """Build a compact analysis report for a firmware image."""
    identity = extract_identity(data)
    strings = find_strings(data)
    interesting = [
        line
        for line in strings
        if any(term in line.lower() for term in INTERESTING_TERMS)
    ]
    pages = extract_web_pages(data)
    return {
        "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "model": identity.model,
        "version": identity.version,
        "urls": find_urls(data),
        "ipv4": find_ipv4s(data),
        "web_pages": len(pages),
        "interesting": interesting[:200],
        "pages": pages,
    }


def multipart_body(data: bytes, boundary: str) -> bytes:
    """Build the multipart body used by the HF-LPB100 web upgrade form."""
    prefix = (
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="CMD"\r\n\r\n'
        "SW_UPLOAD\r\n"
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="files"; '
        f'filename="{MULTIPART_FILENAME}"\r\n'
        "Content-Type: application/octet-stream\r\n\r\n"
    ).encode("ascii")
    suffix = f"\r\n--{boundary}--\r\n".encode("ascii")
    return prefix + data + suffix


def make_boundary() -> str:
    """Return a boundary in the same shape as the official app."""
    return "----------" + format(int(time.time() * 1_000_000), "x")


def basic_auth_header(user: str, password: str | None) -> str:
    """Build an HTTP Basic Authorization value."""
    token = base64.b64encode(f"{user}:{password or ''}".encode()).decode("ascii")
    return "Basic " + token


def fetch_url(
    url: str,
    *,
    user: str | None = None,
    password: str | None = None,
    timeout: float = 15.0,
) -> tuple[int, dict[str, str], bytes]:
    """Fetch a URL, optionally with HTTP Basic auth."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    if user is not None:
        request.add_header("Authorization", basic_auth_header(user, password))
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return (
            response.status,
            {key.lower(): value for key, value in response.headers.items()},
            response.read(),
        )


def _mac_bytes(mac: str) -> bytes:
    try:
        return protocol.parse_mac(mac)
    except ValueError as error:
        raise ToolError(f"invalid MAC address {mac!r}") from error


def build_cloud_packet(
    mac: str,
    subcommand: int,
    payload: bytes = b"",
    *,
    sequence: int = 1,
) -> bytes:
    """Build a cloud get/set join packet."""
    return protocol.build_join(
        _mac_bytes(mac),
        sequence,
        subcommand,
        payload,
    )


def parse_cloud_ip(data: bytes) -> str | None:
    """Parse a cloud notification IP response."""
    if len(data) <= 18 or data[16] != protocol.CMD_JOIN:
        return None
    if data[17] != CLOUD_GET_SUBCOMMAND:
        return None
    value = data[18:].split(b"\x00", 1)[0].decode("ascii", errors="replace")
    return value or None


def query_cloud_ip(host: str, mac: str, *, timeout: float = 2.0) -> str | None:
    """Read the cloud notification IP from a base."""
    packet = build_cloud_packet(mac, CLOUD_GET_SUBCOMMAND)
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    sock.settimeout(timeout)
    try:
        sock.sendto(packet, (host, DEFAULT_FIRMWARE_PORT))
        while True:
            data, _address = sock.recvfrom(2048)
            value = parse_cloud_ip(data)
            if value is not None:
                return value
    except TimeoutError:
        return None
    finally:
        sock.close()


def cloud_ip_payload(cloud_ip: str) -> bytes:
    """Validate and pad a cloud notification IPv4 address."""
    try:
        address = str(ipaddress.IPv4Address(cloud_ip))
    except ipaddress.AddressValueError as error:
        raise ToolError(f"invalid IPv4 address {cloud_ip!r}") from error
    return address.encode("ascii").ljust(16, b"\x00")[:16]


def set_cloud_ip(
    host: str,
    mac: str,
    cloud_ip: str,
    *,
    timeout: float = 2.0,
) -> bool:
    """Set the cloud notification IP and wait for an ACK."""
    payload = cloud_ip_payload(cloud_ip)
    packet = build_cloud_packet(mac, CLOUD_SET_SUBCOMMAND, payload)
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    sock.settimeout(timeout)
    try:
        sock.sendto(packet, (host, DEFAULT_FIRMWARE_PORT))
        while True:
            data, _address = sock.recvfrom(2048)
            if len(data) >= 17 and data[16] in (
                protocol.CMD_ACK,
                protocol.CMD_JOIN,
            ):
                return True
    except TimeoutError:
        return False
    finally:
        sock.close()


def _read_firmware_file(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except OSError as error:
        raise ToolError(f"cannot read firmware {path}: {error}") from error


def validate_firmware(
    data: bytes,
    *,
    model: str | None = None,
) -> FirmwareIdentity:
    """Validate model/version metadata in a firmware image."""
    identity = extract_identity(data)
    if identity.model is None:
        raise ToolError(
            "this file has no SM_APPVERSION marker; refusing to flash it"
        )
    if model is not None and identity.model != model:
        raise ToolError(
            f"firmware is for {identity.model}, not the requested {model}"
        )
    return identity


def _download(url: str, timeout: float = 30.0) -> bytes:
    try:
        _status, _headers, body = fetch_url(url, timeout=timeout)
    except (urllib.error.URLError, TimeoutError) as error:
        raise ToolError(f"download failed: {url}: {error}") from error
    return body


def download_firmware(
    model: str,
    cache_dir: Path,
    *,
    timeout: float = 30.0,
) -> tuple[Path, bytes]:
    """Download the official per-model firmware into a cache directory."""
    catalog = parse_catalog(_download(CATALOG_URL, timeout).decode("utf-8", "replace"))
    filename = catalog.filename_for(model)
    if not filename:
        raise ToolError(f"{model} is not present in the firmware catalog")
    cache_dir.mkdir(parents=True, exist_ok=True)
    path = cache_dir / filename
    data = _download(FIRMWARE_BASE_URL + filename, timeout)
    path.write_bytes(data)
    return path, data


def upload_firmware(
    host: str,
    data: bytes,
    *,
    port: int = DEFAULT_HTTP_PORT,
    user: str | None = None,
    password: str | None = None,
    timeout: float = 60.0,
    chunk_size: int = 4096,
    chunk_delay: float = 0.05,
) -> tuple[bool, int | None, str]:
    """Upload a firmware image to the HF-LPB100 web upgrade endpoint.

    Returns ``(success, http_status, response_text)``. A connection reset or
    timeout after the body was sent is reported as success with ``None``:
    the module commonly reboots before it can answer.
    """
    if chunk_size <= 0:
        raise ToolError("chunk size must be positive")
    boundary = make_boundary()
    body = multipart_body(data, boundary)
    connection = http.client.HTTPConnection(host, port=port, timeout=timeout)
    try:
        connection.putrequest("POST", UPLOAD_PATH)
        connection.putheader(
            "Content-Type", f"multipart/form-data; boundary={boundary}"
        )
        connection.putheader("Content-Length", str(len(body)))
        connection.putheader("Accept", "*/*")
        connection.putheader("User-Agent", USER_AGENT)
        connection.putheader("Referer", f"http://{host}{WEB_PATH}")
        connection.putheader("Connection", "close")
        if user is not None:
            connection.putheader("Authorization", basic_auth_header(user, password))
        connection.endheaders()
        sent = 0
        while sent < len(body):
            chunk = body[sent : sent + chunk_size]
            connection.send(chunk)
            sent += len(chunk)
            if chunk_delay:
                time.sleep(chunk_delay)
        try:
            response = connection.getresponse()
            text = response.read().decode("utf-8", errors="replace")
            return "uccess" in text, response.status, text
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            return True, None, "connection closed after upload (device likely rebooted)"
    finally:
        connection.close()


def at_webu(
    host: str,
    *,
    port: int = DEFAULT_AT_PORT,
    timeout: float = 2.0,
    set_user: str | None = None,
    set_password: str | None = None,
) -> str:
    """Query or set the HF-LPB100 web login through its UDP AT interface."""
    if set_user is not None:
        if "," in set_user:
            raise ToolError("the web username must not contain a comma")
        command = f"AT+WEBU={set_user},{set_password or ''}\r"
    else:
        command = "AT+WEBU\r"
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(timeout)
    try:
        sock.sendto(command.encode("ascii"), (host, port))
        try:
            data, _address = sock.recvfrom(2048)
        except TimeoutError:
            return ""
        return data.decode("utf-8", errors="replace").strip()
    finally:
        sock.close()


def _print_web_hint() -> None:
    print(
        "The LAN web UI requires HTTP Basic auth.\n"
        f"Try AP mode instead: put the base in pairing mode, connect to "
        f"{DEFAULT_AP_SSID} / {DEFAULT_AP_PASSWORD}, then use --ap.\n"
        "Query or reset the module login in AP mode with:\n"
        "  python -m intel_sensor_kit.firmware at-webu --host 10.10.100.100\n"
        "  python -m intel_sensor_kit.firmware at-webu --host 10.10.100.100 "
        "--set-user admin --set-password admin --yes",
        file=sys.stderr,
    )


def _parse_int(value: str) -> int:
    try:
        return int(value, 0)
    except ValueError as error:
        raise argparse.ArgumentTypeError(f"invalid integer: {value}") from error


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="hpa4911-firmware",
        description=(
            "HPA-4911 / HF-LPB100 firmware, web-login, and cloud-endpoint tools. "
            "Mutating commands are dry-run unless --yes is given."
        ),
    )
    parser.add_argument("--version", action="version", version="0.1.0")
    sub = parser.add_subparsers(dest="command", required=True)

    web = sub.add_parser("web", help="fetch /iweb.html from a base")
    web.add_argument("--host", help="base or module IP")
    web.add_argument("--ap", action="store_true", help=f"use {DEFAULT_AP_HOST}")
    web.add_argument("--url", help="full URL to fetch instead of /iweb.html")
    web.add_argument("--user", help="HTTP Basic username")
    web.add_argument("--password", help="HTTP Basic password")
    web.add_argument("--out", type=Path, help="write the body to this file")
    web.add_argument("--timeout", type=float, default=10.0)

    at = sub.add_parser("at-webu", help="get/set the HF-LPB100 web login over UDP AT")
    at.add_argument("--host", default=DEFAULT_AP_HOST)
    at.add_argument("--port", type=int, default=DEFAULT_AT_PORT)
    at.add_argument("--timeout", type=float, default=2.0)
    at.add_argument("--set-user", help="set the web username")
    at.add_argument("--set-password", help="set the web password")
    at.add_argument("--yes", action="store_true", help="apply the change")

    at_cmd = sub.add_parser("at", help="send one AT command over UDP 48899")
    at_cmd.add_argument("at_command", help="AT command, without CR/LF")
    at_cmd.add_argument("--host", default=DEFAULT_AP_HOST)
    at_cmd.add_argument("--port", type=int, default=DEFAULT_AT_PORT)
    at_cmd.add_argument("--timeout", type=float, default=1.5)
    at_cmd.add_argument("--collect-all", action="store_true")
    at_cmd.add_argument("--no-handshake", action="store_true")
    at_cmd.add_argument(
        "--terminator",
        choices=["CR", "CRLF", "NONE"],
        default="CR",
    )

    catalog = sub.add_parser("catalog", help="show or download official firmware")
    catalog.add_argument("--download", metavar="MODEL", help="download a model image")
    catalog.add_argument(
        "--dir",
        type=Path,
        default=Path.home() / ".cache" / "intel-sensor-kit" / "firmware",
        help="firmware cache directory",
    )
    catalog.add_argument("--timeout", type=float, default=30.0)

    flash = sub.add_parser("flash", help="upload firmware to /data_success.html")
    flash.add_argument("--host", help="base IP")
    flash.add_argument("--ap", action="store_true", help=f"use {DEFAULT_AP_HOST}")
    flash.add_argument("--model", default=DEFAULT_MODEL)
    flash.add_argument("--file", type=Path, help="local .bin (default: download model)")
    flash.add_argument("--dir", type=Path, help="download cache directory")
    flash.add_argument("--user", help="HTTP Basic username")
    flash.add_argument("--password", help="HTTP Basic password")
    flash.add_argument("--port", type=int, default=DEFAULT_HTTP_PORT)
    flash.add_argument("--timeout", type=float, default=60.0)
    flash.add_argument("--chunk-delay", type=float, default=0.05)
    flash.add_argument("--yes", action="store_true", help="actually upload")
    flash.add_argument("--force", action="store_true", help="skip model mismatch check")

    cloud_get = sub.add_parser("cloud-get", help="read the cloud notification IP")
    cloud_get.add_argument("--host", required=True)
    cloud_get.add_argument("--mac", required=True)
    cloud_get.add_argument("--timeout", type=float, default=2.0)

    version = sub.add_parser(
        "version", help="read the base and component firmware versions"
    )
    version.add_argument("--host", required=True)
    version.add_argument("--mac", required=True)
    version.add_argument("--timeout", type=float, default=2.0)
    version.add_argument("--json", action="store_true")

    cloud_set = sub.add_parser("cloud-set", help="set the cloud notification IP")
    cloud_set.add_argument("--host", required=True)
    cloud_set.add_argument("--mac", required=True)
    cloud_set.add_argument("--cloud-ip", required=True)
    cloud_set.add_argument("--timeout", type=float, default=2.0)
    cloud_set.add_argument("--yes", action="store_true", help="apply the change")

    listen = sub.add_parser("cloud-listen", help="capture UDP traffic after redirecting")
    listen.add_argument("--host", default="0.0.0.0")
    listen.add_argument(
        "--port",
        type=int,
        action="append",
        dest="ports",
        help="UDP port to bind (repeatable; default 20911)",
    )
    listen.add_argument("--out", type=Path, help="append JSONL packets to this file")
    listen.add_argument("--timeout", type=float, default=0.0, help="stop after N seconds")
    listen.add_argument("--hex", action="store_true", help="print packet hex")

    analyze = sub.add_parser("analyze", help="analyse a .bin image")
    analyze.add_argument("--file", type=Path, required=True)
    analyze.add_argument("--json", action="store_true", help="emit JSON")
    analyze.add_argument("--extract-web", type=Path, help="write embedded HTML pages")
    analyze.add_argument("--strings-out", type=Path, help="write printable strings")

    disasm = sub.add_parser("disassemble", help="run an installed ARM disassembler")
    disasm.add_argument("--file", type=Path, required=True)
    disasm.add_argument("--arch", default="armv7-m")
    disasm.add_argument("--base", type=_parse_int, default=0)
    disasm.add_argument("--count", type=_parse_int, default=200)
    return parser


def _cmd_web(args: argparse.Namespace) -> int:
    host = args.host or (DEFAULT_AP_HOST if args.ap else None)
    if not host and not args.url:
        raise ToolError("use --host, --ap, or --url")
    url = args.url or f"http://{host}{WEB_PATH}"
    try:
        status, _headers, body = fetch_url(
            url,
            user=args.user,
            password=args.password,
            timeout=args.timeout,
        )
    except urllib.error.HTTPError as error:
        body = error.read().decode("utf-8", errors="replace")
        print(f"HTTP {error.code} from {url}", file=sys.stderr)
        if error.code == 401:
            _print_web_hint()
        else:
            print(body, file=sys.stderr)
        return 1
    except (urllib.error.URLError, TimeoutError) as error:
        raise ToolError(f"cannot reach {url}: {error}") from error
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_bytes(body)
        print(
            f"HTTP {status}, {len(body)} bytes written to {args.out}",
            file=sys.stderr,
        )
    else:
        sys.stdout.buffer.write(body)
        if body and not body.endswith(b"\n"):
            sys.stdout.buffer.write(b"\n")
    return 0


def _cmd_at(args: argparse.Namespace) -> int:
    try:
        client = UdpAtTransport(args.host, port=args.port)
        reply = client.exchange(
            args.at_command,
            terminator=args.terminator,
            collect_all=args.collect_all or auto_collect(args.at_command),
            timeout=args.timeout,
            handshake=not args.no_handshake,
        )
    except AtTimeout as error:
        print(f"No reply: {error}", file=sys.stderr)
        return 1
    except AtError as error:
        print(f"AT error: {error}", file=sys.stderr)
        return 2
    if reply.handshake:
        print("Handshake reply (discarded):", file=sys.stderr)
        for item in reply.handshake:
            print(f"  {item.text!r}", file=sys.stderr)
    print(f"> {reply.wire.strip()!r}")
    for item in reply.replies:
        print(f"{item.source}: {item.text}")
    return 0


def _cmd_at_webu(args: argparse.Namespace) -> int:
    if args.set_user is None and args.set_password is not None:
        raise ToolError("--set-password also requires --set-user")
    if args.set_user is not None and not args.yes:
        print(
            f"Would set the web login on {args.host}:{args.port} to "
            f"{args.set_user!r}. Rerun with --yes to apply.",
            file=sys.stderr,
        )
        return 0
    if args.set_user is not None:
        response = at_webu(
            args.host,
            port=args.port,
            timeout=args.timeout,
            set_user=args.set_user,
            set_password=args.set_password,
        )
        if not response:
            print(f"No response from {args.host}:{args.port}.", file=sys.stderr)
            return 1
        print(response)
    response = at_webu(args.host, port=args.port, timeout=args.timeout)
    if not response:
        print(
            f"No response from {args.host}:{args.port}.\n"
            "The AT interface is normally available in AP/setup mode (or over "
            "the module UART), not on the normal LAN.",
            file=sys.stderr,
        )
        return 1
    print(response)
    return 0


def _cmd_catalog(args: argparse.Namespace) -> int:
    catalog = parse_catalog(_download(CATALOG_URL, args.timeout).decode("utf-8", "replace"))
    if args.download:
        filename = catalog.filename_for(args.download)
        if not filename:
            raise ToolError(f"{args.download} is not in the firmware catalog")
        data = _download(FIRMWARE_BASE_URL + filename, args.timeout)
        args.dir.mkdir(parents=True, exist_ok=True)
        path = args.dir / filename
        path.write_bytes(data)
        identity = extract_identity(data)
        print(f"{path}")
        print(f"size: {len(data)}")
        print(f"sha256: {hashlib.sha256(data).hexdigest()}")
        print(f"identity: {identity.label}")
        return 0
    for model in sorted(catalog.products):
        version = catalog.version_for(model)
        filename = catalog.filename_for(model)
        print(f"{model:12} {version or '?':10} {filename or '?'}")
    return 0


def _cmd_flash(args: argparse.Namespace) -> int:
    host = args.host or (DEFAULT_AP_HOST if args.ap else None)
    if not host:
        raise ToolError("use --host or --ap")
    if args.file:
        data = _read_firmware_file(args.file)
        source = str(args.file)
    else:
        cache_dir = args.dir or Path.home() / ".cache" / "intel-sensor-kit" / "firmware"
        path, data = download_firmware(args.model, cache_dir, timeout=args.timeout)
        source = str(path)
    identity = validate_firmware(data, model=None if args.force else args.model)
    if identity.model != args.model and not args.force:
        raise ToolError(
            f"{source} is {identity.model}, but --model is {args.model}; "
            "use --force only if you are certain"
        )
    print(f"target: {host}:{args.port}{UPLOAD_PATH}")
    print(f"source: {source}")
    print(f"firmware: {identity.label}")
    print(f"size: {len(data)} bytes")
    print(f"sha256: {hashlib.sha256(data).hexdigest()}")
    if not args.yes:
        print(
            "Dry run only. This uploads the image and reboots the base.\n"
            "Rerun with --yes to flash.",
            file=sys.stderr,
        )
        return 0
    print("uploading; do not remove power...", file=sys.stderr)
    ok, status, text = upload_firmware(
        host,
        data,
        port=args.port,
        user=args.user,
        password=args.password,
        timeout=args.timeout,
        chunk_delay=args.chunk_delay,
    )
    print(f"http status: {status if status is not None else 'connection closed'}")
    if text:
        print(text.strip()[:500])
    if not ok:
        if status == 401:
            _print_web_hint()
        print(
            "Upload was not acknowledged. Check power, the AP/LAN connection, "
            "and whether the base is still reachable before retrying.",
            file=sys.stderr,
        )
        return 1
    print(
        "Upload accepted. The base should reboot; verify its firmware version "
        "with the daemon or an enumerate query.",
        file=sys.stderr,
    )
    return 0


def query_enumeration(
    host: str,
    mac: str,
    *,
    timeout: float = 2.0,
) -> protocol.Enumeration | None:
    """Read the model/firmware enumeration from a base."""
    packet = protocol.build_join(
        _mac_bytes(mac), 1, protocol.JOIN_ENUMERATE_ALL
    )
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    sock.settimeout(timeout)
    try:
        sock.sendto(packet, (host, DEFAULT_FIRMWARE_PORT))
        while True:
            data, _address = sock.recvfrom(2048)
            enumeration = protocol.parse_enumeration(data)
            if enumeration is not None:
                return enumeration
    except TimeoutError:
        return None
    finally:
        sock.close()


def version_pairs(raw: str) -> list[tuple[str, str]]:
    """Split an enumeration string into model/version pairs."""
    parts = [part for part in raw.split(",") if part]
    return [
        (parts[index], parts[index + 1])
        for index in range(0, len(parts) - 1, 2)
    ]


def _cmd_version(args: argparse.Namespace) -> int:
    enumeration = query_enumeration(args.host, args.mac, timeout=args.timeout)
    if enumeration is None:
        raise ToolError(
            f"no enumeration response from {args.host}; check the MAC and UDP 20910"
        )
    pairs = version_pairs(enumeration.raw)
    if args.json:
        json.dump(
            {
                "model": enumeration.device_model,
                "firmware": enumeration.firmware_version,
                "raw": enumeration.raw,
                "components": [
                    {"model": model, "version": version}
                    for model, version in pairs
                ],
            },
            sys.stdout,
            indent=2,
        )
        sys.stdout.write("\n")
    else:
        print(f"model: {enumeration.device_model}")
        print(f"firmware: {enumeration.firmware_version}")
        for model, version in pairs:
            print(f"  {model}: {version}")
        if len(pairs) == 0:
            print(f"raw: {enumeration.raw}")
    return 0


def _cmd_cloud_get(args: argparse.Namespace) -> int:
    value = query_cloud_ip(args.host, args.mac, timeout=args.timeout)
    if value is None:
        raise ToolError(
            f"no cloud-IP response from {args.host}; check the MAC and UDP 20910"
        )
    print(value)
    return 0


def _cmd_cloud_set(args: argparse.Namespace) -> int:
    current = query_cloud_ip(args.host, args.mac, timeout=args.timeout)
    print(f"current cloud IP: {current or 'unknown'}")
    if not args.yes:
        message = f"Would set cloud IP to {args.cloud_ip}. Rerun with --yes to apply."
        if current:
            message += f"\nRollback: --cloud-ip {current}"
        print(message, file=sys.stderr)
        return 0
    if not set_cloud_ip(args.host, args.mac, args.cloud_ip, timeout=args.timeout):
        raise ToolError("no ACK from the base; the cloud IP was not changed")
    value = query_cloud_ip(args.host, args.mac, timeout=args.timeout)
    print(f"new cloud IP: {value or 'unknown'}")
    if value != args.cloud_ip:
        print("warning: read-back does not match the requested IP", file=sys.stderr)
        return 1
    if current:
        print(
            f"rollback: python -m intel_sensor_kit.firmware cloud-set "
            f"--host {args.host} --mac {args.mac} --cloud-ip {current} --yes"
        )
    return 0


def _cmd_cloud_listen(args: argparse.Namespace) -> int:
    ports = args.ports or [DEFAULT_FIRMWARE_PORT, DEFAULT_STATUS_PORT]
    sockets: list[socket.socket] = []
    for port in ports:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((args.host, port))
        except OSError as error:
            sock.close()
            print(f"warning: cannot bind UDP {port}: {error}", file=sys.stderr)
            continue
        sockets.append(sock)
        print(f"listening on {args.host}:{port}", file=sys.stderr)
    if not sockets:
        raise ToolError("could not bind any capture port")
    deadline = time.monotonic() + args.timeout if args.timeout else None
    stream = None
    if args.out:
        stream = args.out.open("a", encoding="utf-8")
    try:
        while True:
            if deadline is not None and time.monotonic() >= deadline:
                break
            timeout = 0.5
            if deadline is not None:
                timeout = max(0.0, min(timeout, deadline - time.monotonic()))
            ready, _write, _error = select.select(sockets, [], [], timeout)
            for sock in ready:
                data, address = sock.recvfrom(65535)
                now = time.time()
                command = data[16] if len(data) > 16 else None
                subcommand = data[17] if len(data) > 17 else None
                record = {
                    "time": now,
                    "source": address[0],
                    "source_port": address[1],
                    "size": len(data),
                    "command": command,
                    "subcommand": subcommand,
                    "hex": data.hex(),
                }
                print(
                    f"{time.strftime('%H:%M:%S', time.localtime(now))} "
                    f"{address[0]}:{address[1]} len={len(data)} "
                    f"cmd={command} sub={subcommand}",
                    file=sys.stderr,
                )
                if args.hex:
                    print(data.hex())
                if stream:
                    stream.write(json.dumps(record) + "\n")
                    stream.flush()
    except KeyboardInterrupt:
        pass
    finally:
        for sock in sockets:
            sock.close()
        if stream:
            stream.close()
    return 0


def _cmd_analyze(args: argparse.Namespace) -> int:
    data = _read_firmware_file(args.file)
    report = analyze_firmware(data)
    pages = report.pop("pages")
    if args.extract_web:
        args.extract_web.mkdir(parents=True, exist_ok=True)
        for index, page in enumerate(pages, start=1):
            (args.extract_web / f"page-{index:02d}.html").write_text(
                page, encoding="utf-8", errors="replace"
            )
        print(f"wrote {len(pages)} pages to {args.extract_web}", file=sys.stderr)
    if args.strings_out:
        args.strings_out.write_text("\n".join(find_strings(data)), encoding="utf-8")
    if args.json:
        json.dump(report, sys.stdout, indent=2)
        sys.stdout.write("\n")
    else:
        print(f"file: {args.file}")
        print(f"size: {report['size']}")
        print(f"sha256: {report['sha256']}")
        print(f"identity: {report['model']} {report['version']}")
        print(f"web pages: {report['web_pages']}")
        print("urls:")
        for value in report["urls"]:
            print(f"  {value}")
        print("ipv4:")
        for value in report["ipv4"]:
            print(f"  {value}")
        print("interesting strings:")
        for value in report["interesting"]:
            print(f"  {value}")
    return 0


def _find_tool(name: str) -> str | None:
    """Find a tool in PATH or in the versioned LLVM directories."""
    found = shutil.which(name)
    if found:
        return found
    for pattern in (f"/usr/lib/llvm-*/bin/{name}", f"/usr/local/opt/llvm*/bin/{name}"):
        matches = sorted(Path("/").glob(pattern.lstrip("/")))
        if matches:
            return str(matches[-1])
    return None


def _cmd_disassemble(args: argparse.Namespace) -> int:
    data = _read_firmware_file(args.file)
    arm_objdump = _find_tool("arm-none-eabi-objdump")
    if arm_objdump:
        command = [
            arm_objdump,
            "-D",
            "-b",
            "binary",
            "-m",
            args.arch,
            f"--adjust-vma=0x{args.base:x}",
            f"--stop-address=0x{args.base + args.count * 4:x}",
            str(args.file),
        ]
        print("running:", " ".join(command), file=sys.stderr)
        return subprocess.call(command)
    llvm_objdump = _find_tool("llvm-objdump")
    llvm_objcopy = _find_tool("llvm-objcopy")
    if llvm_objdump and llvm_objcopy:
        import tempfile

        with tempfile.TemporaryDirectory(prefix="hpa4911-disasm-") as directory:
            elf = Path(directory) / "firmware.elf"
            copy_command = [
                llvm_objcopy,
                "-I",
                "binary",
                "-O",
                "elf32-littlearm",
                "-B",
                "arm",
                str(args.file),
                str(elf),
            ]
            print("running:", " ".join(copy_command), file=sys.stderr)
            if subprocess.call(copy_command) != 0:
                return 1
            command = [
                llvm_objdump,
                "-D",
                "--triple=thumbv7m-none-eabi",
                "-j",
                ".data",
                f"--start-address=0x{args.base:x}",
                f"--stop-address=0x{args.base + args.count * 4:x}",
                str(elf),
            ]
            print("running:", " ".join(command), file=sys.stderr)
            return subprocess.call(command)
    r2 = _find_tool("r2")
    if r2:
        command = [
            r2,
            "-q",
            "-a",
            "arm",
            "-b",
            "16",
            "-m",
            f"0x{args.base:x}",
            "-c",
            f"pd {args.count}",
            str(args.file),
        ]
        print("running:", " ".join(command), file=sys.stderr)
        return subprocess.call(command)
    print(
        "No ARM disassembler found. Install arm-none-eabi-binutils, radare2, "
        "or use Ghidra (ARM Cortex little-endian, base 0x0).\n"
        f"image size: {len(data)} bytes",
        file=sys.stderr,
    )
    return 1


def main(argv: list[str] | None = None) -> int:
    """Run the firmware toolkit."""
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        handlers = {
            "web": _cmd_web,
            "at-webu": _cmd_at_webu,
            "at": _cmd_at,
            "catalog": _cmd_catalog,
            "flash": _cmd_flash,
            "version": _cmd_version,
            "cloud-get": _cmd_cloud_get,
            "cloud-set": _cmd_cloud_set,
            "cloud-listen": _cmd_cloud_listen,
            "analyze": _cmd_analyze,
            "disassemble": _cmd_disassemble,
        }
        return handlers[args.command](args)
    except ToolError as error:
        print(f"hpa4911-firmware: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
