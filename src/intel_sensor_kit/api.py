"""Pure REST API handler.

The handler is transport-independent: it takes a method, path, headers, and
body and returns an ``ApiResponse``. The HTTP server wrapper is intentionally
thin so the API can be unit-tested without sockets.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from urllib.parse import parse_qs, urlparse

from . import protocol
from .agent import Agent, KitState
from .at import (
    DEFAULT_AT_TIMEOUT,
    AtClient,
    AtError,
    AtRequestError,
    AtTimeout,
    UdpAtTransport,
    auto_collect,
    is_sensitive_command,
    redact_at_command,
    redact_at_text,
)
from .events import EventBus
from .history import CloudLogRecord, HistoryRecord, HistoryStore
from .report import render_report

MODE_NAMES: dict[str, int] = {
    "off": protocol.MODE_OFF,
    "cool": protocol.MODE_COOL,
    "heat": protocol.MODE_HEAT,
    "dry": protocol.MODE_DRY,
    "fan": protocol.MODE_FAN,
    "auto": protocol.MODE_AUTO,
}
FAN_NAMES: dict[str, int] = {
    "low": protocol.FAN_LOW,
    "medium": protocol.FAN_MEDIUM,
    "high": protocol.FAN_HIGH,
    "auto": protocol.FAN_AUTO,
}
MODE_LABELS = {value: name for name, value in MODE_NAMES.items()}
FAN_LABELS = {value: name for name, value in FAN_NAMES.items()}
LOG_KINDS = {"debug", "key_request", "time_sync"}


@dataclass(frozen=True)
class ApiResponse:
    """Transport-independent HTTP response."""

    status: int
    body: bytes
    content_type: str = "application/json"


class Api:
    """REST API over an Agent and a HistoryStore."""

    def __init__(
        self,
        agent: Agent,
        history: HistoryStore,
        *,
        token: str | None = None,
        event_bus: EventBus | None = None,
        clock: Callable[[], float] = time.time,
        at_client_factory: Callable[[str], AtClient] | None = None,
    ) -> None:
        self.agent = agent
        self.history = history
        self.token = token
        self.event_bus = event_bus
        self._clock = clock
        self._at_client_factory = at_client_factory or (
            lambda host: UdpAtTransport(host)
        )

    def handle(
        self,
        method: str,
        path: str,
        headers: Mapping[str, str] | None = None,
        body: bytes = b"",
    ) -> ApiResponse:
        """Handle one request."""
        method = method.upper()
        parsed = urlparse(path)
        segments = [segment for segment in parsed.path.split("/") if segment]

        if method == "GET" and segments == ["health"]:
            return _json(200, {"ok": True, "kits": len(self.agent.states)})

        query = parse_qs(parsed.query)
        query_token = query.get("token", [None])[0]
        if not self.authorized(headers, query_token):
            return _error(401, "unauthorized")

        payload: dict[str, Any] | None = None
        if method == "POST" and body:
            try:
                decoded = json.loads(body)
            except json.JSONDecodeError:
                return _error(400, "invalid JSON")
            if not isinstance(decoded, dict):
                return _error(400, "JSON body must be an object")
            payload = decoded

        if method == "GET" and segments == ["kits"]:
            return _json(200, self.snapshot())

        if method == "GET" and segments == ["logs"]:
            raw_kit = query.get("kit", [None])[0]
            return self._logs(raw_kit, query)

        if len(segments) >= 2 and segments[0] == "kits":
            name = segments[1]
            try:
                state = self.agent.states[name]
            except KeyError:
                return _error(404, "kit not found")

            if method == "GET" and len(segments) == 2:
                return _json(200, _state_dict(state, self._clock()))

            if method == "GET" and len(segments) == 3 and segments[2] == "history":
                query = parse_qs(parsed.query)
                raw_limit = query.get("limit", ["100"])[0]
                try:
                    limit = int(raw_limit)
                except ValueError:
                    return _error(400, "invalid limit")
                if limit < 1:
                    return _error(400, "invalid limit")
                limit = min(limit, 1000)
                rows = self.history.recent(name, limit=limit)
                return _json(200, {"history": [_history_dict(row) for row in rows]})

            if method == "GET" and len(segments) == 3 and segments[2] == "logs":
                return self._logs(name, query)

            if method == "GET" and len(segments) == 3 and segments[2] == "ir":
                return _json(
                    200,
                    {"ir": _ir_dict_for_state(state, self._clock())},
                )

            if (
                method == "POST"
                and len(segments) == 4
                and segments[2] == "ir"
                and segments[3] == "query"
            ):
                return _command(self.agent.query_ir(name))

            if method == "GET" and len(segments) == 3 and segments[2] == "report":
                return self._report(name, parsed)

            if method == "POST" and len(segments) == 3:
                action = segments[2]
                if action == "at":
                    return self._at_command(state, payload or {})
                if action == "resync":
                    result = self.agent.resync(name)
                    if not any(result.values()):
                        return _error(500, "command failed")
                    return _json(200, {"ok": True, **result})
                if action == "on":
                    return _command(self.agent.turn_on(name))
                if action == "off":
                    return _command(self.agent.turn_off(name))
                if action == "mode":
                    return self._mode(name, payload)
                if action == "temperature":
                    return self._temperature(name, payload)
                if action == "fan":
                    return self._fan(name, payload)
                if action == "learn":
                    return self._learn(name, payload)
                if action == "beep":
                    return _command(self.agent.beep(name))
                if action == "codec":
                    return self._codec(name, payload)
                if action == "calibrate":
                    return _command(self.agent.calibrate_and_store(name))

        return _error(404, "not found")

    def _report(self, name: str, parsed: Any) -> ApiResponse:
        query = parse_qs(parsed.query)
        now = self._clock()
        try:
            from_ts = (
                _parse_timestamp(query["from"][0])
                if "from" in query
                else now - 86400
            )
            to_ts = (
                _parse_timestamp(query["to"][0])
                if "to" in query
                else now
            )
        except ValueError as err:
            return _error(400, str(err))
        if to_ts <= from_ts:
            return _error(400, "invalid time range")

        rows = self.history.range(name, from_ts, to_ts)
        summary = self.history.summary(name, from_ts, to_ts)
        html = render_report(
            name,
            rows,
            summary,
            from_ts,
            to_ts,
            token=self.token,
        )
        return ApiResponse(
            status=200,
            body=html.encode("utf-8"),
            content_type="text/html; charset=utf-8",
        )

    def _mode(self, name: str, payload: dict[str, Any] | None) -> ApiResponse:
        if not payload or "mode" not in payload:
            return _error(400, "mode is required")
        try:
            mode = _parse_mode(payload["mode"])
            kwargs: dict[str, Any] = {}
            if "fan" in payload:
                kwargs["fan"] = _parse_fan(payload["fan"])
            if "flags" in payload:
                kwargs["flags"] = _parse_flags(payload["flags"])
            if "temperature" in payload:
                kwargs["temperature"] = _parse_temperature(payload["temperature"])
        except (TypeError, ValueError) as err:
            return _error(400, str(err))

        return _command(self.agent.set_mode(name, mode, **kwargs))

    def _temperature(self, name: str, payload: dict[str, Any] | None) -> ApiResponse:
        if not payload or "temperature" not in payload:
            return _error(400, "temperature is required")
        try:
            temperature = _parse_temperature(payload["temperature"])
        except (TypeError, ValueError) as err:
            return _error(400, str(err))
        return _command(self.agent.set_temperature(name, temperature))

    def _fan(self, name: str, payload: dict[str, Any] | None) -> ApiResponse:
        if not payload or "fan" not in payload:
            return _error(400, "fan is required")
        try:
            fan = _parse_fan(payload["fan"])
        except (TypeError, ValueError) as err:
            return _error(400, str(err))
        return _command(self.agent.set_fan(name, fan))

    def _learn(self, name: str, payload: dict[str, Any] | None) -> ApiResponse:
        if not payload or "enabled" not in payload:
            return _error(400, "enabled is required")
        enabled = payload["enabled"]
        if not isinstance(enabled, bool):
            return _error(400, "enabled must be a boolean")
        return _command(self.agent.set_learn_mode(name, enabled))

    def _codec(self, name: str, payload: dict[str, Any] | None) -> ApiResponse:
        if not payload or "codec" not in payload:
            return _error(400, "codec is required")
        try:
            codec = _parse_byte(payload["codec"], "codec")
            sensor = _parse_byte(payload.get("sensor", 0), "sensor")
        except (TypeError, ValueError) as err:
            return _error(400, str(err))
        return _command(self.agent.set_codec(name, codec, sensor))

    def _at_command(
        self,
        state: KitState,
        payload: Mapping[str, Any],
    ) -> ApiResponse:
        command = payload.get("command")
        if not isinstance(command, str) or not command.strip():
            return _error(400, "command is required")
        command = command.strip()

        terminator = payload.get("terminator", "CR")
        if not isinstance(terminator, str) or terminator.upper() not in {
            "CR",
            "CRLF",
            "NONE",
        }:
            return _error(400, "terminator must be CR, CRLF, or NONE")

        collect_all = payload.get("collect_all")
        if collect_all is not None and not isinstance(collect_all, bool):
            return _error(400, "collect_all must be a boolean")

        handshake = payload.get("handshake", True)
        if not isinstance(handshake, bool):
            return _error(400, "handshake must be a boolean")

        redact = payload.get("redact", True)
        if not isinstance(redact, bool):
            return _error(400, "redact must be a boolean")

        timeout = payload.get("timeout", DEFAULT_AT_TIMEOUT)
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)):
            return _error(400, "timeout must be a number")
        timeout = float(timeout)
        if not 0.1 <= timeout <= 10.0:
            return _error(400, "timeout must be between 0.1 and 10.0")

        host = state.config.host
        try:
            client = self._at_client_factory(host)
            reply = client.exchange(
                command,
                terminator=terminator.upper(),
                collect_all=(
                    collect_all
                    if collect_all is not None
                    else auto_collect(command)
                ),
                timeout=timeout,
                handshake=handshake,
            )
        except AtTimeout as error:
            return _error(504, str(error))
        except AtRequestError as error:
            return _error(400, str(error))
        except AtError as error:
            return _error(502, str(error))

        sensitive = is_sensitive_command(command)
        echo_command = redact_at_command(command) if redact else command
        wire = redact_at_command(reply.wire) if redact else reply.wire
        replies: list[dict[str, Any]] = []
        for item in reply.replies:
            text = redact_at_text(command, item.text) if redact else item.text
            entry: dict[str, Any] = {
                "source": item.source,
                "text": text,
            }
            if not (redact and sensitive):
                entry["hex"] = item.raw.hex()
            replies.append(entry)
        text = redact_at_text(command, reply.text) if redact else reply.text
        return _json(
            200,
            {
                "ok": True,
                "kit": state.config.name,
                "host": host,
                "command": echo_command,
                "wire": wire,
                "handshake": [item.text for item in reply.handshake],
                "replies": replies,
                "text": text,
                "redacted": bool(redact and sensitive),
            },
        )

    def _logs(
        self,
        name: str | None,
        query: Mapping[str, list[str]],
    ) -> ApiResponse:
        raw_limit = query.get("limit", ["200"])[0]
        try:
            limit = int(raw_limit)
        except ValueError:
            return _error(400, "invalid limit")
        if limit < 1:
            return _error(400, "invalid limit")
        limit = min(limit, 1000)

        kind = query.get("kind", [None])[0]
        if kind is not None and kind not in LOG_KINDS:
            return _error(400, "invalid kind")

        rows = self.history.recent_logs(name, limit=limit, kind=kind)
        return _json(200, {"logs": [_log_dict(row) for row in rows]})

    def snapshot(self) -> dict[str, Any]:
        """Return all kit states."""
        now = self._clock()
        return {
            "kits": [_state_dict(state, now) for state in self.agent.states.values()]
        }

    def state_dict(self, name: str) -> dict[str, Any]:
        """Return one kit state. Raises KeyError for an unknown kit."""
        return _state_dict(self.agent.states[name], self._clock())

    def authorized(
        self,
        headers: Mapping[str, str] | None = None,
        query_token: str | None = None,
    ) -> bool:
        """Check header or query-string authentication."""
        if self.token is None:
            return True
        if query_token is not None and query_token == self.token:
            return True
        return self._authorized(headers)

    def _authorized(self, headers: Mapping[str, str] | None) -> bool:
        if self.token is None:
            return True

        lowered = {key.lower(): value for key, value in (headers or {}).items()}
        authorization = lowered.get("authorization", "")
        if authorization.lower().startswith("bearer "):
            provided = authorization[7:].strip()
        else:
            provided = lowered.get("x-api-token", "")
        return provided == self.token


def _command(result: bool) -> ApiResponse:
    if not result:
        return _error(500, "command failed")
    return _json(200, {"ok": True})


def _state_dict(state: KitState, now: float) -> dict[str, Any]:
    return {
        "name": state.config.name,
        "host": state.config.host,
        "mac": protocol.format_mac(protocol.parse_mac(state.config.mac)),
        "model": state.model,
        "firmware": state.firmware,
        "online": state.online,
        "last_seen": state.last_seen,
        "last_subscribe": state.last_subscribe,
        "last_poll": state.last_poll,
        "failures": state.failures,
        "last_error": state.last_error,
        "status": _status_dict(state.status) if state.status else None,
        "ir": _ir_dict_for_state(state, now),
        "learn_mode": state.learn_mode,
        "detected_codec": state.detected_codec,
        "configured_codec": state.configured_codec,
        "configured_sensor": state.configured_sensor,
    }


def _status_dict(status: protocol.Status) -> dict[str, Any]:
    return {
        "mode": MODE_LABELS.get(status.mode, f"unknown({status.mode})"),
        "mode_raw": status.mode,
        "fan": FAN_LABELS.get(status.fan, f"unknown({status.fan})"),
        "fan_raw": status.fan,
        "flags": status.flags,
        "is_on": status.is_on,
        "measured_temperature": status.measured_temperature,
        "target_temperature": status.target_temperature,
        "timer_on_minutes": status.timer_on_minutes,
        "timer_off_minutes": status.timer_off_minutes,
    }


def _ir_dict_for_state(state: KitState, now: float) -> dict[str, Any] | None:
    return _ir_dict(
        state.ir_status,
        low_mv=state.config.battery_low_mv,
        now=now,
        updated_at=state.ir_status_at,
    )


def _ir_dict(
    status: protocol.IRStatus | None,
    *,
    low_mv: int = 3500,
    now: float = 0.0,
    updated_at: float | None = None,
) -> dict[str, Any] | None:
    if status is None:
        return None
    present = status.present
    return {
        "rssi": status.rssi,
        "battery": status.battery,
        "ir_mac": status.ir_mac,
        "present": present,
        "low_battery": present and status.battery < low_mv,
        "age_seconds": (
            None
            if updated_at is None
            else round(max(0.0, now - updated_at), 3)
        ),
    }


def _history_dict(row: HistoryRecord) -> dict[str, Any]:
    return {
        "timestamp": row.timestamp,
        "kit": row.kit,
        "online": row.online,
        "mode": MODE_LABELS.get(row.mode, f"unknown({row.mode})"),
        "mode_raw": row.mode,
        "fan": FAN_LABELS.get(row.fan, f"unknown({row.fan})"),
        "fan_raw": row.fan,
        "flags": row.flags,
        "measured_temperature": row.measured_temperature,
        "target_temperature": row.target_temperature,
        "timer_on_minutes": row.timer_on_minutes,
        "timer_off_minutes": row.timer_off_minutes,
    }


def _log_dict(row: CloudLogRecord) -> dict[str, Any]:
    return {
        "id": row.id,
        "timestamp": row.timestamp,
        "kit": row.kit,
        "source_ip": row.source_ip,
        "source_mac": row.source_mac,
        "command": row.command,
        "subcommand": row.subcommand,
        "kind": row.kind,
        "text": row.text,
        "hex": row.raw_hex,
    }


def _parse_timestamp(value: str) -> float:
    try:
        return float(value)
    except ValueError:
        try:
            return datetime.fromisoformat(value).timestamp()
        except ValueError as err:
            raise ValueError("invalid timestamp") from err


def _parse_byte(value: object, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{field} must be an integer")
    if not 0 <= value <= 0xFF:
        raise ValueError(f"{field} must be in 0..255")
    return value


def _parse_mode(value: object) -> int:
    if isinstance(value, bool):
        raise TypeError("invalid mode")
    if isinstance(value, int):
        if value not in MODE_LABELS:
            raise ValueError("invalid mode")
        return value
    if isinstance(value, str):
        try:
            return MODE_NAMES[value]
        except KeyError as err:
            raise ValueError("invalid mode") from err
    raise ValueError("invalid mode")


def _parse_fan(value: object) -> int:
    if isinstance(value, bool):
        raise TypeError("invalid fan")
    if isinstance(value, int):
        if value not in FAN_LABELS:
            raise ValueError("invalid fan")
        return value
    if isinstance(value, str):
        try:
            return FAN_NAMES[value]
        except KeyError as err:
            raise ValueError("invalid fan") from err
    raise ValueError("invalid fan")


def _parse_flags(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError("invalid flags")
    if not 0 <= value <= 0xFF:
        raise ValueError("invalid flags")
    return value


def _parse_temperature(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError("invalid temperature")
    return float(value)


def _json(status: int, data: object) -> ApiResponse:
    return ApiResponse(
        status=status,
        body=json.dumps(data).encode("utf-8"),
        content_type="application/json",
    )


def _error(status: int, message: str) -> ApiResponse:
    return _json(status, {"error": message})
