"""BGH Smart Control Kit (HPA-4911) UDP wire protocol.

This module is intentionally pure: it builds and parses packets and does not
open sockets. The transport layer lives elsewhere.
"""

from __future__ import annotations

from dataclasses import dataclass

PROTOCOL_VERSION = 0
HEADER_SIZE = 17

MAC_NONE = b"\x00" * 6
MAC_BROADCAST = b"\xff" * 6

# Command IDs
CMD_ACK = 128
CMD_NAK = 129
CMD_DEBUG = 245
CMD_STATUS = 253
CMD_PING = 224
CMD_PING_REPLY = 240
CMD_POLL = 228
CMD_JOIN = 161
CMD_JOINED = 130
CMD_SET_MODE = 97
CMD_HVAC_COMMAND = 98
CMD_CUSTOM = 162
CMD_LEAVE = 175
CMD_REBOOT = 164
CMD_TIME_SYNC = 251
CMD_CLOUD_KEEPALIVE = 255

# Join subcommands
JOIN_ENUMERATE = 1
JOIN_ENUMERATE_RESPONSE = 2
JOIN_WIFI = 3
JOIN_ENUMERATE_ALL = 4
JOIN_SCAN = 5
JOIN_SCAN_RESPONSE = 6
JOIN_KEY_REQUEST = 9
JOIN_SET_KEY = 10
JOIN_SUBSCRIBE = 12
JOIN_UNSUBSCRIBE = 13

# Custom subcommands
CUSTOM_SET_CODEC = 88
CUSTOM_LEARN_MODE = 90
CUSTOM_IR_STATUS = 92
CUSTOM_CODEC_NOTIFICATION = 95
CUSTOM_CALIBRATE_STORE = 100
CUSTOM_AMBIENT_OFFSET = 101

# HVAC modes
MODE_OFF = 0
MODE_COOL = 1
MODE_HEAT = 2
MODE_DRY = 3
MODE_FAN = 4
MODE_AUTO = 254

# Fan values
FAN_LOW = 1
FAN_MEDIUM = 2
FAN_HIGH = 3
FAN_AUTO = 255


@dataclass(frozen=True)
class Header:
    """Parsed 17-byte packet header."""

    version: int
    source_mac: bytes
    destination_mac: bytes
    sequence: int
    source_endpoint: int
    destination_endpoint: int
    command: int


@dataclass(frozen=True)
class Status:
    """HVAC status report (command 253, status type 6)."""

    mode: int
    fan: int
    flags: int
    measured_temperature: float
    target_temperature: float
    timer_on_minutes: int
    timer_off_minutes: int

    @property
    def is_on(self) -> bool:
        """Return True when the unit is not off."""
        return self.mode != MODE_OFF


@dataclass(frozen=True)
class Enumeration:
    """Device enumeration response (join subcommand 2)."""

    device_model: str
    firmware_version: str
    raw: str


@dataclass(frozen=True)
class IRStatus:
    """IR-unit status response (custom subcommand 92)."""

    rssi: int
    battery: int
    ir_mac: str | None

    @property
    def present(self) -> bool:
        """Whether the base reports a powered IR unit with a usable link."""
        return self.battery > 0 and 1 <= self.rssi <= 100


def _byte(value: int, field: str) -> int:
    if not 0 <= value <= 0xFF:
        raise ValueError(f"{field} must be in 0..255, got {value}")
    return value


def parse_mac(value: str | bytes) -> bytes:
    """Parse a MAC address from common string formats or bytes."""
    if isinstance(value, bytes):
        if len(value) != 6:
            raise ValueError(f"MAC must be 6 bytes, got {len(value)}")
        return value

    cleaned = value.replace(":", "").replace("-", "").replace(".", "")
    if len(cleaned) != 12:
        raise ValueError(f"Invalid MAC address: {value!r}")
    try:
        return bytes.fromhex(cleaned)
    except ValueError as err:
        raise ValueError(f"Invalid MAC address: {value!r}") from err


def format_mac(mac: bytes) -> str:
    """Format a 6-byte MAC as lowercase colon-separated hex."""
    if len(mac) != 6:
        raise ValueError(f"MAC must be 6 bytes, got {len(mac)}")
    return ":".join(f"{byte:02x}" for byte in mac)


def build_header(
    destination_mac: bytes,
    sequence: int,
    command: int,
    *,
    source_mac: bytes = MAC_NONE,
    source_endpoint: int = 0,
    destination_endpoint: int = 0,
    version: int = PROTOCOL_VERSION,
) -> bytes:
    """Build a 17-byte protocol header."""
    if len(source_mac) != 6:
        raise ValueError("source_mac must be 6 bytes")
    if len(destination_mac) != 6:
        raise ValueError("destination_mac must be 6 bytes")

    return (
        bytes([_byte(version, "version")])
        + source_mac
        + destination_mac
        + bytes(
            [
                _byte(sequence, "sequence"),
                _byte(source_endpoint, "source_endpoint"),
                _byte(destination_endpoint, "destination_endpoint"),
                _byte(command, "command"),
            ]
        )
    )


def parse_header(data: bytes) -> Header:
    """Parse a 17-byte protocol header."""
    if len(data) < HEADER_SIZE:
        raise ValueError(f"Packet too short: {len(data)} < {HEADER_SIZE}")

    return Header(
        version=data[0],
        source_mac=data[1:7],
        destination_mac=data[7:13],
        sequence=data[13],
        source_endpoint=data[14],
        destination_endpoint=data[15],
        command=data[16],
    )


def cloud_log_kind(data: bytes, header: Header | None = None) -> str | None:
    """Classify a cloud/telemetry packet worth persisting.

    The sender is the header's ``source_mac`` (bytes 1-6); the source IP is
    only a fallback. Returns ``"debug"``, ``"key_request"``, or
    ``"time_sync"``, or ``None`` for ordinary status/IR/keep-alive packets.
    """
    if header is None:
        if len(data) < HEADER_SIZE:
            return None
        try:
            header = parse_header(data)
        except ValueError:
            return None
    if header.command == CMD_DEBUG:
        return "debug"
    if (
        header.command == CMD_JOIN
        and len(data) > HEADER_SIZE
        and data[17] == JOIN_KEY_REQUEST
    ):
        return "key_request"
    if header.command == CMD_TIME_SYNC:
        return "time_sync"
    return None


def build_join(
    destination_mac: bytes,
    sequence: int,
    subcommand: int,
    payload: bytes = b"",
    *,
    source_mac: bytes = MAC_NONE,
    source_endpoint: int = 0,
    destination_endpoint: int = 0,
) -> bytes:
    """Build a join/enumeration/subscription command."""
    return (
        build_header(
            destination_mac,
            sequence,
            CMD_JOIN,
            source_mac=source_mac,
            source_endpoint=source_endpoint,
            destination_endpoint=destination_endpoint,
        )
        + bytes([_byte(subcommand, "subcommand")])
        + payload
    )


def build_ping(destination_mac: bytes, sequence: int) -> bytes:
    """Build a ping command."""
    return build_header(destination_mac, sequence, CMD_PING) + b"\x01A"


def build_poll(
    destination_mac: bytes,
    sequence: int,
    destination_endpoint: int = 1,
) -> bytes:
    """Build a status poll command."""
    return build_header(
        destination_mac,
        sequence,
        CMD_POLL,
        destination_endpoint=destination_endpoint,
    )


def build_set_mode(
    destination_mac: bytes,
    sequence: int,
    *,
    mode: int,
    fan: int,
    flags: int,
    temperature: float,
    destination_endpoint: int = 1,
) -> bytes:
    """Build an HVAC SetMode command."""
    raw_temperature = round(temperature * 100)
    if not -32768 <= raw_temperature <= 32767:
        raise ValueError(f"temperature out of range: {temperature}")

    payload = bytes(
        [
            _byte(mode, "mode"),
            _byte(fan, "fan"),
            _byte(flags, "flags"),
        ]
    ) + raw_temperature.to_bytes(2, "little", signed=True)

    return (
        build_header(
            destination_mac,
            sequence,
            CMD_SET_MODE,
            destination_endpoint=destination_endpoint,
        )
        + payload
    )


def build_custom(
    destination_mac: bytes,
    sequence: int,
    subcommand: int,
    params: bytes = b"",
    *,
    destination_endpoint: int = 0,
) -> bytes:
    """Build a custom command."""
    return (
        build_header(
            destination_mac,
            sequence,
            CMD_CUSTOM,
            destination_endpoint=destination_endpoint,
        )
        + bytes([_byte(subcommand, "subcommand")])
        + params
    )


def parse_status(data: bytes) -> Status | None:
    """Parse a 29-byte HVAC status report, or return None."""
    if len(data) < 29 or data[16] != CMD_STATUS or data[17] != 6:
        return None

    return Status(
        mode=data[18],
        fan=data[19],
        flags=data[20],
        measured_temperature=int.from_bytes(data[21:23], "little", signed=True) / 100.0,
        target_temperature=int.from_bytes(data[23:25], "little", signed=True) / 100.0,
        timer_on_minutes=int.from_bytes(data[25:27], "little"),
        timer_off_minutes=int.from_bytes(data[27:29], "little"),
    )


def parse_enumeration(data: bytes) -> Enumeration | None:
    """Parse an enumeration response, or return None."""
    if (
        len(data) <= HEADER_SIZE
        or data[16] != CMD_JOIN
        or data[17] != JOIN_ENUMERATE_RESPONSE
    ):
        return None

    text = data[18:].decode("utf-8", errors="replace").rstrip("\x00")
    parts = text.split(",")
    return Enumeration(
        device_model=parts[0] if parts else "",
        firmware_version=parts[1] if len(parts) > 1 else "",
        raw=text,
    )


def parse_ir_status(data: bytes) -> IRStatus | None:
    """Parse an IR-unit status response, or return None."""
    if (
        len(data) < HEADER_SIZE + 4
        or data[16] != CMD_CUSTOM
        or data[17] != CUSTOM_IR_STATUS
    ):
        return None

    ir_mac = format_mac(data[-6:]) if len(data) >= HEADER_SIZE + 36 else None
    return IRStatus(
        rssi=data[18],
        battery=int.from_bytes(data[19:21], "little"),
        ir_mac=ir_mac,
    )


def parse_codec_notification(data: bytes) -> int | None:
    """Parse a learned-codec notification (custom subcommand 95)."""
    if (
        len(data) < HEADER_SIZE + 2
        or data[16] != CMD_CUSTOM
        or data[17] != CUSTOM_CODEC_NOTIFICATION
    ):
        return None
    return data[18]


def parse_debug(data: bytes) -> str | None:
    """Parse a debug text broadcast."""
    if len(data) <= HEADER_SIZE or data[16] != CMD_DEBUG:
        return None
    return data[HEADER_SIZE:].decode("ascii", errors="replace").rstrip("\x00").strip()
