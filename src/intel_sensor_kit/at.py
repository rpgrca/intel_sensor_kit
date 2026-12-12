"""HF-LPB100 AT command client, golden replay, and response parsers.

The HPA-4911 base uses an HF-LPB100 module with an ASCII AT interface on UDP
48899. A session is::

    HF-A11ASSISTHREAD      # discovery, no CR/LF
    +ok                    # handshake, no CR/LF; reply may be +ERR=-1 or empty
    AT+COMMAND\\r           # one command, CR only

Replies are UDP datagrams and may be late, duplicated, split, or missing. Use
one socket for the whole session and ignore datagrams from other hosts.

The golden helpers replay a captured fixture so unit tests do not need a real
base. The fixture format is documented in ``tests/golden/hf_lpb100_at.json``.
"""

from __future__ import annotations

import json
import re
import socket
import time
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

AT_PORT = 48899
AT_DISCOVERY = "HF-A11ASSISTHREAD"
AT_HANDSHAKE = "+ok"
DEFAULT_AT_TIMEOUT = 1.5
DEFAULT_HANDSHAKE_TIMEOUT = 0.3
DEFAULT_QUIET_WINDOW = 0.25
MAX_AT_DATAGRAM = 4096
MAX_AT_REPLIES = 256

TERMINATORS: dict[str, str] = {"CR": "\r", "CRLF": "\r\n", "NONE": ""}
GOLDEN_SCHEMA = "intel_sensor_kit.hf_at_golden/v1"
SENSITIVE_PREFIXES = ("AT+WSKEY", "AT+WEBU")

_MAC12 = re.compile(r"^[0-9A-Fa-f]{12}$")
_IPV4 = re.compile(r"^\d{1,3}(?:\.\d{1,3}){3}$")


class AtError(RuntimeError):
    """Base class for AT interface failures."""


class AtTimeout(AtError):
    """The module did not answer discovery or the command."""


class AtRequestError(AtError):
    """The requested command or terminator is invalid."""


@dataclass(frozen=True)
class AtDatagram:
    """One UDP datagram received from the module."""

    source: str
    raw: bytes
    text: str

    @classmethod
    def from_bytes(cls, source: str, raw: bytes) -> AtDatagram:
        # Keep leading spaces (AT+H is indented) but drop line endings.
        return cls(
            source=source,
            raw=raw,
            text=raw.decode("utf-8", "replace").rstrip("\r\n"),
        )


@dataclass(frozen=True)
class AtReply:
    """The handshake reply and command replies for one exchange."""

    command: str
    wire: str
    handshake: tuple[AtDatagram, ...] = ()
    replies: tuple[AtDatagram, ...] = ()

    @property
    def text(self) -> str:
        return "\n".join(item.text for item in self.replies)

    @property
    def ok(self) -> bool:
        return bool(self.replies)


class AtClient(Protocol):
    """Anything that can exchange one AT command (real UDP or a golden stub)."""

    def exchange(
        self,
        command: str,
        *,
        terminator: str = "CR",
        collect_all: bool = False,
        timeout: float = DEFAULT_AT_TIMEOUT,
        handshake: bool = True,
    ) -> AtReply:
        """Send one command and return its replies."""


def build_wire(command: str, terminator: str = "CR") -> str:
    """Return the exact bytes to send for a command, as text."""
    value = command.strip()
    if not value:
        raise AtRequestError("AT command is empty")
    if "\r" in value or "\n" in value:
        raise AtRequestError("AT command must be a single line")
    if value in (AT_DISCOVERY, AT_HANDSHAKE):
        return value
    key = terminator.strip().upper()
    if key not in TERMINATORS:
        raise AtRequestError(
            f"invalid terminator: {terminator!r} (use CR, CRLF, or NONE)"
        )
    return value + TERMINATORS[key]


def auto_collect(command: str) -> bool:
    """AT+H and AT+WSCAN span multiple datagrams; collect them all."""
    value = command.strip().upper()
    return value == "AT+H" or value.startswith("AT+WSCAN")


class UdpAtTransport:
    """Run discovery, handshake, and one command on a single UDP socket."""

    def __init__(
        self,
        host: str,
        *,
        port: int = AT_PORT,
        handshake_timeout: float = DEFAULT_HANDSHAKE_TIMEOUT,
        quiet_window: float = DEFAULT_QUIET_WINDOW,
    ) -> None:
        self.host = host
        self.port = port
        self.handshake_timeout = handshake_timeout
        self.quiet_window = quiet_window

    def _collect(
        self,
        sock: socket.socket,
        payload: bytes,
        target: tuple[str, int],
        *,
        timeout: float,
        collect_all: bool,
        expected_source: str | None = None,
        quiet_window: float | None = None,
    ) -> list[AtDatagram]:
        quiet = self.quiet_window if quiet_window is None else quiet_window
        sock.sendto(payload, target)
        deadline = time.monotonic() + max(0.01, timeout)
        results: list[AtDatagram] = []
        last = time.monotonic()
        while time.monotonic() < deadline and len(results) < MAX_AT_REPLIES:
            remaining = deadline - time.monotonic()
            if results and collect_all:
                wait = min(quiet, max(0.01, remaining))
            else:
                wait = max(0.01, remaining)
            sock.settimeout(wait)
            try:
                raw, address = sock.recvfrom(MAX_AT_DATAGRAM)
            except TimeoutError:
                if results and collect_all:
                    if time.monotonic() - last >= quiet:
                        break
                    continue
                if results:
                    break
                continue
            source = address[0]
            if expected_source is not None and source != expected_source:
                continue
            results.append(AtDatagram.from_bytes(source, raw))
            last = time.monotonic()
            if not collect_all:
                break
        return results

    def exchange(
        self,
        command: str,
        *,
        terminator: str = "CR",
        collect_all: bool = False,
        timeout: float = DEFAULT_AT_TIMEOUT,
        handshake: bool = True,
    ) -> AtReply:
        wire = build_wire(command, terminator)
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(max(0.1, timeout))
        try:
            target = (self.host, self.port)
            discovery = self._collect(
                sock,
                AT_DISCOVERY.encode("ascii"),
                target,
                timeout=max(0.2, min(1.0, timeout)),
                collect_all=False,
                quiet_window=self.quiet_window,
            )
            if not discovery:
                raise AtTimeout(
                    f"no discovery reply from {self.host}:{self.port}; "
                    "check the base AP/LAN address and UDP 48899"
                )
            source = discovery[0].source
            if wire == AT_DISCOVERY:
                return AtReply(
                    command=command,
                    wire=wire,
                    replies=tuple(discovery),
                )
            handshake_replies: tuple[AtDatagram, ...] = ()
            if wire == AT_HANDSHAKE:
                handshake_replies = tuple(
                    self._collect(
                        sock,
                        AT_HANDSHAKE.encode("ascii"),
                        (source, self.port),
                        timeout=self.handshake_timeout,
                        collect_all=True,
                        expected_source=source,
                    )
                )
                return AtReply(
                    command=command,
                    wire=wire,
                    replies=handshake_replies,
                )
            if handshake:
                # The +ok reply is often +ERR=-1. Read and discard it so it
                # cannot be mistaken for the command reply.
                handshake_replies = tuple(
                    self._collect(
                        sock,
                        AT_HANDSHAKE.encode("ascii"),
                        (source, self.port),
                        timeout=self.handshake_timeout,
                        collect_all=True,
                        expected_source=source,
                    )
                )
            replies = tuple(
                self._collect(
                    sock,
                    wire.encode("ascii"),
                    (source, self.port),
                    timeout=timeout,
                    collect_all=collect_all,
                    expected_source=source,
                )
            )
            if not replies:
                raise AtTimeout(
                    f"no reply to {wire.strip()!r} from {source}:{self.port}"
                )
            return AtReply(
                command=command,
                wire=wire,
                handshake=handshake_replies,
                replies=replies,
            )
        finally:
            sock.close()


@dataclass(frozen=True)
class GoldenExchange:
    """One recorded command/reply pair."""

    id: str
    send: str
    replies: tuple[str, ...] = ()
    status: str = "verified"
    note: str | None = None
    variants: Mapping[str, tuple[str, ...]] = field(default_factory=dict)


class GoldenAtTransport:
    """Replay a captured golden fixture instead of sending UDP packets.

    This is the stub used by unit tests and by future firmware comparisons.
    """

    def __init__(
        self,
        exchanges: Iterable[GoldenExchange],
        *,
        handshake_replies: Sequence[str] = ("+ERR=-1",),
        source: str = "golden",
    ) -> None:
        self._exchanges = {item.send: item for item in exchanges}
        self._handshake = tuple(handshake_replies)
        self.source = source

    @classmethod
    def from_path(cls, path: str | Path) -> GoldenAtTransport:
        return golden_transport_from_data(load_golden(path))

    def _datagram(self, text: str) -> AtDatagram:
        return AtDatagram.from_bytes(
            self.source,
            (text + "\r\n").encode("utf-8"),
        )

    def exchange(
        self,
        command: str,
        *,
        terminator: str = "CR",
        collect_all: bool = False,
        timeout: float = DEFAULT_AT_TIMEOUT,
        handshake: bool = True,
        variant: str | None = None,
    ) -> AtReply:
        wire = build_wire(command, terminator)
        exchange = self._exchanges.get(wire)
        if exchange is None:
            raise AtRequestError(f"no golden exchange for {wire!r}")
        texts = exchange.replies
        if variant is not None and variant in exchange.variants:
            texts = exchange.variants[variant]
        if not texts:
            raise AtTimeout(f"golden exchange {exchange.id!r} has no reply")
        handshake_replies: tuple[AtDatagram, ...] = ()
        if handshake and wire not in (AT_DISCOVERY, AT_HANDSHAKE):
            handshake_replies = tuple(
                self._datagram(item) for item in self._handshake
            )
        return AtReply(
            command=command,
            wire=wire,
            handshake=handshake_replies,
            replies=tuple(self._datagram(item) for item in texts),
        )


def load_golden(path: str | Path) -> dict[str, Any]:
    """Load and minimally validate a golden fixture."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if data.get("schema") != GOLDEN_SCHEMA:
        raise ValueError(
            f"unsupported golden schema: {data.get('schema')!r}"
        )
    exchanges = data.get("exchanges")
    if not isinstance(exchanges, list) or not exchanges:
        raise ValueError("golden fixture has no exchanges")
    for item in exchanges:
        if not isinstance(item, dict) or not isinstance(item.get("send"), str):
            raise TypeError("each golden exchange needs a 'send' string")
    return data


def golden_transport_from_data(
    data: Mapping[str, Any],
) -> GoldenAtTransport:
    transport = data.get("transport", {})
    handshake = transport.get("handshake_replies", ["+ERR=-1"])
    exchanges = []
    for raw in data.get("exchanges", []):
        variants = {
            str(key): tuple(value)
            for key, value in (raw.get("variants") or {}).items()
        }
        replies = tuple(raw.get("replies") or ())
        if not replies and isinstance(raw.get("reply_text"), str):
            replies = tuple(raw["reply_text"].splitlines())
        exchanges.append(
            GoldenExchange(
                id=str(raw.get("id", raw["send"])),
                send=str(raw["send"]),
                replies=replies,
                status=str(raw.get("status", "verified")),
                note=raw.get("note"),
                variants=variants,
            )
        )
    return GoldenAtTransport(exchanges, handshake_replies=tuple(handshake))


def normalize_at_text(
    text: str,
    normalizers: Sequence[Mapping[str, str]],
) -> str:
    """Apply the fixture's regex normalizers (IP/MAC/SSID/etc.)."""
    result = text
    for rule in normalizers:
        pattern = rule.get("pattern")
        if not pattern:
            continue
        result = re.sub(
            pattern,
            rule.get("replacement", ""),
            result,
            flags=re.MULTILINE,
        )
    return result


def is_sensitive_command(command: str) -> bool:
    value = command.strip().upper()
    return any(value.startswith(prefix) for prefix in SENSITIVE_PREFIXES)


def redact_at_command(command: str) -> str:
    """Mask the secret part of an AT+WSKEY/AT+WEBU command."""
    value = command
    upper = value.strip().upper()
    if upper.startswith("AT+WSKEY="):
        match = re.match(
            r"(?i)^(AT\+WSKEY=[^,]+,[^,]+,)([^\r\n]*)([\r\n]*)$",
            value,
        )
        if match:
            return match.group(1) + "<redacted>" + match.group(3)
    if upper.startswith("AT+WEBU="):
        match = re.match(r"(?i)^(AT\+WEBU=)([^\r\n]*)([\r\n]*)$", value)
        if match:
            return match.group(1) + "<redacted>" + match.group(3)
    return value


def redact_at_text(command: str, text: str) -> str:
    """Mask the Wi-Fi key or web login in a reply."""
    upper = command.strip().upper()
    if upper.startswith("AT+WSKEY"):
        return re.sub(
            r"(?im)^(\+ok=[^,]+,[^,]+,).*$",
            r"\1<redacted>",
            text,
        )
    if upper.startswith("AT+WEBU"):
        return re.sub(r"(?im)^(\+ok=).*$", r"\1<redacted>", text)
    return text


@dataclass(frozen=True)
class AtDiscovery:
    ip: str
    mac: str
    model: str


def parse_discovery(text: str) -> AtDiscovery | None:
    for line in text.splitlines():
        parts = line.strip().split(",")
        if len(parts) < 3:
            continue
        if _IPV4.match(parts[0]) and _MAC12.match(parts[1]):
            return AtDiscovery(
                ip=parts[0],
                mac=parts[1].upper(),
                model=",".join(parts[2:]),
            )
    return None


def parse_wmode(text: str) -> str | None:
    value = text.strip()
    if value.startswith("+ok="):
        value = value[4:].strip()
    return value.upper() if value.upper() in {"AP", "STA"} else None


@dataclass(frozen=True)
class AtLink:
    ssid: str
    bssid: str | None = None


def parse_wslk(text: str) -> AtLink | None:
    value = text.strip()
    if value.startswith("+ok="):
        value = value[4:].strip()
    if value == "Disconnected":
        return None
    match = re.match(r"^(.*)\(([0-9A-Fa-f:]{17})\)$", value)
    if match:
        return AtLink(ssid=match.group(1), bssid=match.group(2).upper())
    return AtLink(ssid=value)


@dataclass(frozen=True)
class AtWifiNetwork:
    channel: int
    ssid: str
    bssid: str
    security: str
    rssi: int


def parse_wscan(text: str) -> list[AtWifiNetwork]:
    networks: list[AtWifiNetwork] = []
    for line in text.splitlines():
        value = line.strip()
        if not value or value.startswith("+ok") or value.lower().startswith("ch,"):
            continue
        parts = [part.strip() for part in value.split(",", 4)]
        if len(parts) != 5:
            continue
        try:
            channel = int(parts[0])
            rssi = int(parts[4])
        except ValueError:
            continue
        networks.append(
            AtWifiNetwork(
                channel=channel,
                ssid=parts[1],
                bssid=parts[2],
                security=parts[3],
                rssi=rssi,
            )
        )
    return networks
