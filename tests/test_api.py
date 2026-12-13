"""Unit tests for the pure REST API handler."""

from __future__ import annotations

import json
import unittest
from collections.abc import Callable
from pathlib import Path

from intel_sensor_kit import protocol
from intel_sensor_kit.agent import KitConfig, KitState
from intel_sensor_kit.api import Api, ApiResponse
from intel_sensor_kit.at import AtClient, AtTimeout, GoldenAtTransport
from intel_sensor_kit.history import CloudLogRecord, HistoryRecord, HistorySummary

HOST = "192.168.1.50"
MAC = bytes.fromhex("aabbccddeeff")
TOKEN = "secret"
GOLDEN = Path(__file__).parent / "golden" / "hf_lpb100_at.json"
STATUS = protocol.Status(
    mode=protocol.MODE_COOL,
    fan=protocol.FAN_MEDIUM,
    flags=0x10,
    measured_temperature=24.3,
    target_temperature=24.0,
    timer_on_minutes=0,
    timer_off_minutes=0,
)
IR_STATUS = protocol.IRStatus(rssi=71, battery=3723, ir_mac="fe:46:10:3e:8b:aa")
HISTORY_ROW = HistoryRecord(
    timestamp=1.0,
    kit="office",
    online=True,
    mode=protocol.MODE_COOL,
    fan=protocol.FAN_MEDIUM,
    flags=0x10,
    measured_temperature=24.3,
    target_temperature=24.0,
    timer_on_minutes=0,
    timer_off_minutes=0,
)
SUMMARY = HistorySummary(
    start=0.0,
    end=200.0,
    count=1,
    min_measured=24.3,
    max_measured=24.3,
    avg_measured=24.3,
    min_target=24.0,
    max_target=24.0,
    avg_target=24.0,
    on_seconds=1.0,
    off_seconds=0.0,
    mode_counts={protocol.MODE_COOL: 1},
)
CLOUD_LOG = CloudLogRecord(
    id=1,
    timestamp=2.0,
    kit="office",
    source_ip=HOST,
    source_mac="aa:bb:cc:dd:ee:ff",
    command=protocol.CMD_DEBUG,
    subcommand=66,
    kind="debug",
    text="BLE NAK [41]",
    raw_hex="f5",
)


def make_state(
    name: str = "office",
    *,
    status: protocol.Status | None = STATUS,
    ir_status: protocol.IRStatus | None = IR_STATUS,
    ir_status_at: float | None = 90.0,
    online: bool = True,
) -> KitState:
    return KitState(
        config=KitConfig(name=name, host=HOST, mac=MAC),
        status=status,
        ir_status=ir_status,
        ir_status_at=ir_status_at,
        model="HPA-4911",
        firmware="1.0.0.17",
        online=online,
        last_seen=1.0,
    )


class StubAgent:
    def __init__(self, states: dict[str, KitState] | None = None) -> None:
        self.states = states or {"office": make_state()}
        self.calls: list[tuple[object, ...]] = []
        self.result = True
        self.resync_result = {
            "subscribe": True,
            "enumerate": True,
            "poll": True,
        }

    def turn_on(self, name: str) -> bool:
        self.calls.append(("turn_on", name))
        return self.result

    def turn_off(self, name: str) -> bool:
        self.calls.append(("turn_off", name))
        return self.result

    def set_mode(self, name: str, mode: int, **kwargs: object) -> bool:
        self.calls.append(("set_mode", name, mode, kwargs))
        return self.result

    def set_temperature(self, name: str, temperature: float) -> bool:
        self.calls.append(("set_temperature", name, temperature))
        return self.result

    def set_fan(self, name: str, fan: int) -> bool:
        self.calls.append(("set_fan", name, fan))
        return self.result

    def set_learn_mode(self, name: str, enabled: bool) -> bool:
        self.calls.append(("set_learn_mode", name, enabled))
        return self.result

    def beep(self, name: str) -> bool:
        self.calls.append(("beep", name))
        return self.result

    def set_codec(self, name: str, codec: int, sensor: int = 0) -> bool:
        self.calls.append(("set_codec", name, codec, sensor))
        return self.result

    def calibrate_and_store(self, name: str) -> bool:
        self.calls.append(("calibrate_and_store", name))
        return self.result

    def query_ir(self, name: str) -> bool:
        self.calls.append(("query_ir", name))
        return self.result

    def resync(self, name: str) -> dict[str, bool]:
        self.calls.append(("resync", name))
        return dict(self.resync_result)


class StubHistory:
    def __init__(self, rows: list[HistoryRecord] | None = None) -> None:
        self.rows = rows if rows is not None else [HISTORY_ROW]
        self.calls: list[tuple[str | None, int]] = []
        self.range_calls: list[tuple[str, float, float]] = []
        self.summary_calls: list[tuple[str, float, float]] = []
        self.log_rows: list[CloudLogRecord] = []
        self.log_calls: list[tuple[str | None, int, str | None]] = []

    def recent(self, kit: str | None = None, limit: int = 100) -> list[HistoryRecord]:
        self.calls.append((kit, limit))
        return self.rows[:limit]

    def range(self, kit: str, from_ts: float, to_ts: float) -> list[HistoryRecord]:
        self.range_calls.append((kit, from_ts, to_ts))
        return [
            row for row in self.rows if from_ts <= row.timestamp <= to_ts
        ]

    def recent_logs(
        self,
        kit: str | None = None,
        limit: int = 200,
        kind: str | None = None,
    ) -> list[CloudLogRecord]:
        self.log_calls.append((kit, limit, kind))
        rows = [
            row
            for row in self.log_rows
            if (kit is None or row.kit == kit)
            and (kind is None or row.kind == kind)
        ]
        return rows[:limit]

    def summary(self, kit: str, from_ts: float, to_ts: float) -> HistorySummary:
        self.summary_calls.append((kit, from_ts, to_ts))
        return SUMMARY


class ApiTests(unittest.TestCase):
    def make_api(
        self,
        *,
        token: str | None = TOKEN,
        agent: StubAgent | None = None,
        history: StubHistory | None = None,
        at_client_factory: Callable[[str], AtClient] | None = None,
    ) -> tuple[Api, StubAgent, StubHistory]:
        agent = agent or StubAgent()
        history = history or StubHistory()
        return Api(
            agent,
            history,
            token=token,
            at_client_factory=at_client_factory,
        ), agent, history

    def call(
        self,
        api: Api,
        method: str,
        path: str,
        *,
        headers: dict[str, str] | None = None,
        payload: object | None = None,
        token: str | None = TOKEN,
    ) -> tuple[ApiResponse, object]:
        actual_headers = dict(headers or {})
        if token is not None and "authorization" not in {
            key.lower() for key in actual_headers
        }:
            actual_headers["Authorization"] = f"Bearer {token}"
        body = b"" if payload is None else json.dumps(payload).encode("utf-8")
        response = api.handle(method, path, actual_headers, body)
        return response, json.loads(response.body)

    def test_health_is_open(self) -> None:
        api, _, _ = self.make_api()

        response, data = self.call(api, "GET", "/health", token=None)

        self.assertEqual(response.status, 200)
        self.assertTrue(data["ok"])
        self.assertEqual(data["kits"], 1)

    def test_auth_required(self) -> None:
        api, _, _ = self.make_api()

        response, data = self.call(api, "GET", "/kits", token=None)
        self.assertEqual(response.status, 401)
        self.assertEqual(data["error"], "unauthorized")

        response, _ = self.call(api, "GET", "/kits", headers={"X-API-Token": TOKEN}, token=None)
        self.assertEqual(response.status, 200)

    def test_no_token_configured_allows_access(self) -> None:
        api, _, _ = self.make_api(token=None)

        response, _ = self.call(api, "GET", "/kits", token=None)

        self.assertEqual(response.status, 200)

    def test_list_and_get_kits(self) -> None:
        api, _, _ = self.make_api()

        response, data = self.call(api, "GET", "/kits")
        self.assertEqual(response.status, 200)
        kit = data["kits"][0]
        self.assertEqual(kit["name"], "office")
        self.assertEqual(kit["host"], HOST)
        self.assertEqual(kit["mac"], "aa:bb:cc:dd:ee:ff")
        self.assertEqual(kit["model"], "HPA-4911")
        self.assertEqual(kit["status"]["mode"], "cool")
        self.assertEqual(kit["ir"]["rssi"], 71)
        self.assertTrue(kit["ir"]["present"])

        response, data = self.call(api, "GET", "/kits/office")
        self.assertEqual(response.status, 200)
        self.assertEqual(data["name"], "office")

    def test_get_unknown_kit(self) -> None:
        api, _, _ = self.make_api()

        response, data = self.call(api, "GET", "/kits/missing")

        self.assertEqual(response.status, 404)
        self.assertEqual(data["error"], "kit not found")

    def test_turn_on_and_off(self) -> None:
        api, agent, _ = self.make_api()

        response, data = self.call(api, "POST", "/kits/office/on")
        self.assertEqual(response.status, 200)
        self.assertTrue(data["ok"])
        self.assertIn(("turn_on", "office"), agent.calls)

        response, _ = self.call(api, "POST", "/kits/office/off")
        self.assertEqual(response.status, 200)
        self.assertIn(("turn_off", "office"), agent.calls)

    def test_command_failure_returns_500(self) -> None:
        agent = StubAgent()
        agent.result = False
        api, _, _ = self.make_api(agent=agent)

        response, data = self.call(api, "POST", "/kits/office/on")

        self.assertEqual(response.status, 500)
        self.assertEqual(data["error"], "command failed")

    def test_resync_endpoint(self) -> None:
        api, agent, _ = self.make_api()

        response, data = self.call(api, "POST", "/kits/office/resync")

        self.assertEqual(response.status, 200)
        self.assertTrue(data["ok"])
        self.assertTrue(data["subscribe"])
        self.assertTrue(data["enumerate"])
        self.assertTrue(data["poll"])
        self.assertIn(("resync", "office"), agent.calls)

    def test_resync_failure_returns_500(self) -> None:
        agent = StubAgent()
        agent.resync_result = {
            "subscribe": False,
            "enumerate": False,
            "poll": False,
        }
        api, _, _ = self.make_api(agent=agent)

        response, data = self.call(api, "POST", "/kits/office/resync")

        self.assertEqual(response.status, 500)
        self.assertEqual(data["error"], "command failed")

    def test_resync_unknown_kit(self) -> None:
        api, _, _ = self.make_api()

        response, data = self.call(api, "POST", "/kits/missing/resync")

        self.assertEqual(response.status, 404)
        self.assertEqual(data["error"], "kit not found")

    def test_at_command_endpoint(self) -> None:
        golden = GoldenAtTransport.from_path(GOLDEN)
        api, _, _ = self.make_api(at_client_factory=lambda host: golden)

        response, data = self.call(
            api,
            "POST",
            "/kits/office/at",
            payload={"command": "AT+WMODE"},
        )

        self.assertEqual(response.status, 200)
        self.assertTrue(data["ok"])
        self.assertEqual(data["command"], "AT+WMODE")
        self.assertEqual(data["wire"], "AT+WMODE\r")
        self.assertEqual(data["handshake"], ["+ERR=-1"])
        self.assertEqual(data["text"], "+ok=STA")
        self.assertEqual(data["replies"][0]["text"], "+ok=STA")
        self.assertIn("hex", data["replies"][0])

    def test_at_command_collects_at_h(self) -> None:
        golden = GoldenAtTransport.from_path(GOLDEN)
        api, _, _ = self.make_api(at_client_factory=lambda host: golden)

        response, data = self.call(
            api,
            "POST",
            "/kits/office/at",
            payload={"command": "AT+H"},
        )

        self.assertEqual(response.status, 200)
        self.assertGreater(len(data["replies"]), 50)
        self.assertIn("AT+WMODE", data["text"])

    def test_at_command_redacts_wskey(self) -> None:
        golden = GoldenAtTransport.from_path(GOLDEN)
        api, _, _ = self.make_api(at_client_factory=lambda host: golden)

        response, data = self.call(
            api,
            "POST",
            "/kits/office/at",
            payload={"command": "AT+WSKEY"},
        )

        self.assertEqual(response.status, 200)
        self.assertTrue(data["redacted"])
        self.assertEqual(data["text"], "+ok=WPA2PSK,AES,<redacted>")
        self.assertNotIn("hex", data["replies"][0])
        self.assertNotIn("<KEY>", data["text"])

    def test_at_command_requires_command(self) -> None:
        api, _, _ = self.make_api()

        response, data = self.call(
            api,
            "POST",
            "/kits/office/at",
            payload={},
        )

        self.assertEqual(response.status, 400)
        self.assertEqual(data["error"], "command is required")

    def test_at_command_validation(self) -> None:
        api, _, _ = self.make_api()
        cases = (
            ({"command": 123}, "command is required"),
            (
                {"command": "AT+WMODE", "collect_all": "yes"},
                "collect_all must be a boolean",
            ),
            (
                {"command": "AT+WMODE", "handshake": "yes"},
                "handshake must be a boolean",
            ),
            (
                {"command": "AT+WMODE", "redact": "yes"},
                "redact must be a boolean",
            ),
            (
                {"command": "AT+WMODE", "timeout": "fast"},
                "timeout must be a number",
            ),
            (
                {"command": "AT+WMODE", "timeout": True},
                "timeout must be a number",
            ),
            (
                {"command": "AT+WMODE", "timeout": 0.01},
                "timeout must be between 0.1 and 10.0",
            ),
        )
        for payload, message in cases:
            with self.subTest(payload=payload):
                response, data = self.call(
                    api,
                    "POST",
                    "/kits/office/at",
                    payload=payload,
                )
                self.assertEqual(response.status, 400)
                self.assertEqual(data["error"], message)

    def test_at_command_rejects_bad_terminator(self) -> None:
        api, _, _ = self.make_api()

        response, data = self.call(
            api,
            "POST",
            "/kits/office/at",
            payload={"command": "AT+WMODE", "terminator": "LF"},
        )

        self.assertEqual(response.status, 400)
        self.assertIn("terminator", data["error"])

    def test_at_command_timeout_returns_504(self) -> None:
        class TimeoutAtClient:
            def exchange(self, command: str, **kwargs: object) -> object:
                raise AtTimeout("no reply")

        api, _, _ = self.make_api(
            at_client_factory=lambda host: TimeoutAtClient(),
        )

        response, data = self.call(
            api,
            "POST",
            "/kits/office/at",
            payload={"command": "AT+WMODE"},
        )

        self.assertEqual(response.status, 504)
        self.assertIn("no reply", data["error"])

    def test_kit_logs_endpoint(self) -> None:
        history = StubHistory()
        history.log_rows = [CLOUD_LOG]
        api, _, _ = self.make_api(history=history)

        response, data = self.call(
            api,
            "GET",
            "/kits/office/logs?limit=5&kind=debug",
        )

        self.assertEqual(response.status, 200)
        self.assertEqual(len(data["logs"]), 1)
        entry = data["logs"][0]
        self.assertEqual(entry["kit"], "office")
        self.assertEqual(entry["source_ip"], HOST)
        self.assertEqual(entry["source_mac"], "aa:bb:cc:dd:ee:ff")
        self.assertEqual(entry["kind"], "debug")
        self.assertEqual(entry["text"], "BLE NAK [41]")
        self.assertEqual(entry["hex"], "f5")
        self.assertEqual(history.log_calls, [("office", 5, "debug")])

    def test_global_logs_endpoint(self) -> None:
        history = StubHistory()
        history.log_rows = [CLOUD_LOG]
        api, _, _ = self.make_api(history=history)

        response, data = self.call(api, "GET", "/logs?kit=office")

        self.assertEqual(response.status, 200)
        self.assertEqual(len(data["logs"]), 1)
        self.assertEqual(history.log_calls, [("office", 200, None)])

    def test_logs_limit_is_bounded(self) -> None:
        history = StubHistory()
        history.log_rows = [CLOUD_LOG]
        api, _, _ = self.make_api(history=history)

        response, _data = self.call(api, "GET", "/kits/office/logs?limit=1")
        self.assertEqual(response.status, 200)
        self.assertEqual(history.log_calls, [("office", 1, None)])

        history.log_calls.clear()
        response, _data = self.call(api, "GET", "/kits/office/logs?limit=5000")
        self.assertEqual(response.status, 200)
        self.assertEqual(history.log_calls, [("office", 1000, None)])

    def test_logs_invalid_limit(self) -> None:
        api, _, _ = self.make_api()
        for path in (
            "/kits/office/logs?limit=0",
            "/kits/office/logs?limit=bad",
            "/logs?limit=0",
        ):
            with self.subTest(path=path):
                response, data = self.call(api, "GET", path)
                self.assertEqual(response.status, 400)
                self.assertEqual(data["error"], "invalid limit")

    def test_logs_reject_invalid_kind(self) -> None:
        api, _, _ = self.make_api()

        response, data = self.call(
            api,
            "GET",
            "/kits/office/logs?kind=nope",
        )

        self.assertEqual(response.status, 400)
        self.assertEqual(data["error"], "invalid kind")

    def test_logs_unknown_kit(self) -> None:
        api, _, _ = self.make_api()

        response, data = self.call(api, "GET", "/kits/missing/logs")

        self.assertEqual(response.status, 404)
        self.assertEqual(data["error"], "kit not found")

    def test_set_mode_with_names(self) -> None:
        api, agent, _ = self.make_api()

        response, data = self.call(
            api,
            "POST",
            "/kits/office/mode",
            payload={
                "mode": "cool",
                "fan": "high",
                "flags": 0x18,
                "temperature": 24.5,
            },
        )

        self.assertEqual(response.status, 200)
        self.assertTrue(data["ok"])
        self.assertEqual(
            agent.calls[-1],
            (
                "set_mode",
                "office",
                protocol.MODE_COOL,
                {"fan": protocol.FAN_HIGH, "flags": 0x18, "temperature": 24.5},
            ),
        )

    def test_set_mode_with_raw_values(self) -> None:
        api, agent, _ = self.make_api()

        response, _ = self.call(
            api,
            "POST",
            "/kits/office/mode",
            payload={"mode": protocol.MODE_HEAT, "fan": protocol.FAN_LOW},
        )

        self.assertEqual(response.status, 200)
        self.assertEqual(agent.calls[-1][2], protocol.MODE_HEAT)
        self.assertEqual(agent.calls[-1][3], {"fan": protocol.FAN_LOW})

    def test_set_mode_validation(self) -> None:
        api, _, _ = self.make_api()

        for payload in (
            {},
            {"mode": "invalid"},
            {"mode": "cool", "fan": "invalid"},
            {"mode": "cool", "flags": 999},
            {"mode": "cool", "temperature": "warm"},
        ):
            with self.subTest(payload=payload):
                response, _ = self.call(
                    api,
                    "POST",
                    "/kits/office/mode",
                    payload=payload,
                )
                self.assertEqual(response.status, 400)

    def test_invalid_json_returns_400(self) -> None:
        api, _, _ = self.make_api()

        response = api.handle(
            "POST",
            "/kits/office/on",
            {"Authorization": f"Bearer {TOKEN}"},
            b"{not-json",
        )

        self.assertEqual(response.status, 400)

    def test_temperature_endpoint(self) -> None:
        api, agent, _ = self.make_api()

        response, _ = self.call(
            api,
            "POST",
            "/kits/office/temperature",
            payload={"temperature": 25.5},
        )
        self.assertEqual(response.status, 200)
        self.assertIn(("set_temperature", "office", 25.5), agent.calls)

        response, _ = self.call(api, "POST", "/kits/office/temperature", payload={})
        self.assertEqual(response.status, 400)

    def test_fan_endpoint(self) -> None:
        api, agent, _ = self.make_api()

        response, _ = self.call(
            api,
            "POST",
            "/kits/office/fan",
            payload={"fan": "high"},
        )
        self.assertEqual(response.status, 200)
        self.assertIn(("set_fan", "office", protocol.FAN_HIGH), agent.calls)

        response, _ = self.call(api, "POST", "/kits/office/fan", payload={})
        self.assertEqual(response.status, 400)

    def test_history_endpoint(self) -> None:
        api, _, history = self.make_api()

        response, data = self.call(api, "GET", "/kits/office/history?limit=10")

        self.assertEqual(response.status, 200)
        self.assertEqual(data["history"][0]["kit"], "office")
        self.assertEqual(history.calls[-1], ("office", 10))

        response, _ = self.call(api, "GET", "/kits/office/history?limit=bad")
        self.assertEqual(response.status, 400)

    def test_report_endpoint(self) -> None:
        api, _, history = self.make_api()

        response = api.handle(
            "GET",
            "/kits/office/report?from=0&to=200",
            {"Authorization": f"Bearer {TOKEN}"},
            b"",
        )

        self.assertEqual(response.status, 200)
        self.assertEqual(response.content_type, "text/html; charset=utf-8")
        html = response.body.decode("utf-8")
        self.assertIn("<svg", html)
        self.assertIn("office", html)
        self.assertEqual(history.range_calls[-1], ("office", 0.0, 200.0))
        self.assertEqual(history.summary_calls[-1], ("office", 0.0, 200.0))

    def test_report_default_range(self) -> None:
        history = StubHistory()
        api = Api(StubAgent(), history, token=TOKEN, clock=lambda: 1000.0)

        response = api.handle(
            "GET",
            "/kits/office/report",
            {"Authorization": f"Bearer {TOKEN}"},
            b"",
        )

        self.assertEqual(response.status, 200)
        self.assertEqual(history.range_calls[-1], ("office", 1000.0 - 86400, 1000.0))
        self.assertEqual(history.summary_calls[-1], ("office", 1000.0 - 86400, 1000.0))

    def test_report_invalid_range(self) -> None:
        api, _, _ = self.make_api()
        headers = {"Authorization": f"Bearer {TOKEN}"}

        for path in (
            "/kits/office/report?from=bad",
            "/kits/office/report?from=200&to=100",
        ):
            with self.subTest(path=path):
                response = api.handle("GET", path, headers, b"")
                self.assertEqual(response.status, 400)

    def test_report_query_token(self) -> None:
        api, _, _ = self.make_api()

        response = api.handle(
            "GET",
            "/kits/office/report?token=secret&from=0&to=200",
            {},
            b"",
        )

        self.assertEqual(response.status, 200)

    def test_report_unknown_kit(self) -> None:
        api, _, _ = self.make_api()

        response = api.handle(
            "GET",
            "/kits/missing/report?from=0&to=200",
            {"Authorization": f"Bearer {TOKEN}"},
            b"",
        )

        self.assertEqual(response.status, 404)

    def test_ir_endpoint(self) -> None:
        api, _, _ = self.make_api()

        response, data = self.call(api, "GET", "/kits/office/ir")

        self.assertEqual(response.status, 200)
        self.assertEqual(data["ir"]["rssi"], 71)
        self.assertEqual(data["ir"]["battery"], 3723)
        self.assertTrue(data["ir"]["present"])
        self.assertFalse(data["ir"]["low_battery"])
        self.assertEqual(
            set(data["ir"]),
            {
                "rssi",
                "battery",
                "ir_mac",
                "present",
                "low_battery",
                "age_seconds",
            },
        )

    def test_ir_status_reports_missing_unit(self) -> None:
        missing = make_state(
            ir_status=protocol.IRStatus(
                rssi=129,
                battery=0,
                ir_mac="fe:46:10:3e:8b:aa",
            ),
            ir_status_at=95.0,
        )
        api = Api(
            StubAgent({"office": missing}),
            StubHistory(),
            token=TOKEN,
            clock=lambda: 100.0,
        )

        ir = api.snapshot()["kits"][0]["ir"]

        self.assertFalse(ir["present"])
        self.assertFalse(ir["low_battery"])
        self.assertAlmostEqual(ir["age_seconds"], 5.0)

    def test_ir_status_reports_low_battery(self) -> None:
        low = make_state(
            ir_status=protocol.IRStatus(
                rssi=60,
                battery=3400,
                ir_mac="fe:46:10:3e:8b:aa",
            ),
            ir_status_at=95.0,
        )
        api = Api(
            StubAgent({"office": low}),
            StubHistory(),
            token=TOKEN,
            clock=lambda: 100.0,
        )

        ir = api.snapshot()["kits"][0]["ir"]

        self.assertTrue(ir["present"])
        self.assertTrue(ir["low_battery"])
        self.assertAlmostEqual(ir["age_seconds"], 5.0)

    def test_learn_endpoint(self) -> None:
        api, agent, _ = self.make_api()

        response, _ = self.call(
            api,
            "POST",
            "/kits/office/learn",
            payload={"enabled": True},
        )

        self.assertEqual(response.status, 200)
        self.assertIn(("set_learn_mode", "office", True), agent.calls)

    def test_learn_requires_enabled_boolean(self) -> None:
        api, _, _ = self.make_api()

        for body in ({}, {"enabled": "yes"}):
            with self.subTest(body=body):
                response, _ = self.call(
                    api, "POST", "/kits/office/learn", payload=body
                )
                self.assertEqual(response.status, 400)

    def test_beep_endpoint(self) -> None:
        api, agent, _ = self.make_api()

        response, _ = self.call(api, "POST", "/kits/office/beep")

        self.assertEqual(response.status, 200)
        self.assertIn(("beep", "office"), agent.calls)

    def test_codec_endpoint(self) -> None:
        api, agent, _ = self.make_api()

        response, _ = self.call(
            api,
            "POST",
            "/kits/office/codec",
            payload={"codec": 60, "sensor": 2},
        )

        self.assertEqual(response.status, 200)
        self.assertIn(("set_codec", "office", 60, 2), agent.calls)

    def test_codec_defaults_to_sensor_zero(self) -> None:
        api, agent, _ = self.make_api()

        response, _ = self.call(
            api,
            "POST",
            "/kits/office/codec",
            payload={"codec": 50},
        )

        self.assertEqual(response.status, 200)
        self.assertIn(("set_codec", "office", 50, 0), agent.calls)

    def test_codec_validation(self) -> None:
        api, _, _ = self.make_api()

        for body in ({}, {"codec": -1}, {"codec": 256}, {"codec": "60"}):
            with self.subTest(body=body):
                response, _ = self.call(
                    api, "POST", "/kits/office/codec", payload=body
                )
                self.assertEqual(response.status, 400)

    def test_calibrate_endpoint(self) -> None:
        api, agent, _ = self.make_api()

        response, _ = self.call(api, "POST", "/kits/office/calibrate")

        self.assertEqual(response.status, 200)
        self.assertIn(("calibrate_and_store", "office"), agent.calls)

    def test_query_ir_endpoint(self) -> None:
        api, agent, _ = self.make_api()

        response, _ = self.call(api, "POST", "/kits/office/ir/query")

        self.assertEqual(response.status, 200)
        self.assertIn(("query_ir", "office"), agent.calls)

    def test_setup_state_fields(self) -> None:
        state = make_state()
        state.learn_mode = True
        state.detected_codec = 60
        state.configured_codec = 50
        state.configured_sensor = 1
        api = Api(StubAgent({"office": state}), StubHistory(), token=TOKEN)

        kit = api.snapshot()["kits"][0]

        self.assertTrue(kit["learn_mode"])
        self.assertEqual(kit["detected_codec"], 60)
        self.assertEqual(kit["configured_codec"], 50)
        self.assertEqual(kit["configured_sensor"], 1)

    def test_query_token_auth(self) -> None:
        api, _, _ = self.make_api()

        response = api.handle("GET", "/kits?token=secret", {}, b"")
        self.assertEqual(response.status, 200)

        response = api.handle("GET", "/kits?token=wrong", {}, b"")
        self.assertEqual(response.status, 401)

    def test_snapshot_and_state_dict(self) -> None:
        api, _, _ = self.make_api()

        snapshot = api.snapshot()
        self.assertEqual(snapshot["kits"][0]["name"], "office")
        self.assertEqual(api.state_dict("office")["name"], "office")
        with self.assertRaises(KeyError):
            api.state_dict("missing")

    def test_authorized_query_token(self) -> None:
        api, _, _ = self.make_api()

        self.assertTrue(api.authorized({}, "secret"))
        self.assertFalse(api.authorized({}, "wrong"))
        self.assertTrue(api.authorized({"X-API-Token": "secret"}))

        no_token = Api(StubAgent(), StubHistory(), token=None)
        self.assertTrue(no_token.authorized({}, None))

    def test_unknown_path(self) -> None:
        api, _, _ = self.make_api()

        response, data = self.call(api, "GET", "/nope")

        self.assertEqual(response.status, 404)
        self.assertEqual(data["error"], "not found")

    def test_state_dict_has_exact_keys(self) -> None:
        api, _, _ = self.make_api()

        self.assertEqual(
            set(api.state_dict("office")),
            {
                "name",
                "host",
                "mac",
                "model",
                "firmware",
                "online",
                "last_seen",
                "last_subscribe",
                "last_poll",
                "failures",
                "last_error",
                "status",
                "ir",
                "learn_mode",
                "detected_codec",
                "configured_codec",
                "configured_sensor",
            },
        )

    def test_status_dict_has_exact_keys_and_unknown_labels(self) -> None:
        unknown = protocol.Status(
            mode=99,
            fan=98,
            flags=0,
            measured_temperature=20.0,
            target_temperature=21.0,
            timer_on_minutes=0,
            timer_off_minutes=0,
        )
        api = Api(
            StubAgent({"office": make_state(status=unknown)}),
            StubHistory(),
            token=TOKEN,
        )

        status = api.state_dict("office")["status"]

        self.assertEqual(
            set(status),
            {
                "mode",
                "mode_raw",
                "fan",
                "fan_raw",
                "flags",
                "is_on",
                "measured_temperature",
                "target_temperature",
                "timer_on_minutes",
                "timer_off_minutes",
            },
        )
        self.assertEqual(status["mode"], "unknown(99)")
        self.assertEqual(status["fan"], "unknown(98)")
        self.assertEqual(status["mode_raw"], 99)
        self.assertEqual(status["fan_raw"], 98)
        self.assertEqual(status["flags"], 0)
        self.assertTrue(status["is_on"])
        self.assertEqual(status["measured_temperature"], 20.0)
        self.assertEqual(status["target_temperature"], 21.0)
        self.assertEqual(status["timer_on_minutes"], 0)
        self.assertEqual(status["timer_off_minutes"], 0)

    def test_history_dict_has_exact_keys(self) -> None:
        api, _, _ = self.make_api()

        response, data = self.call(api, "GET", "/kits/office/history")

        self.assertEqual(response.status, 200)
        self.assertEqual(
            set(data["history"][0]),
            {
                "timestamp",
                "kit",
                "online",
                "mode",
                "mode_raw",
                "fan",
                "fan_raw",
                "flags",
                "measured_temperature",
                "target_temperature",
                "timer_on_minutes",
                "timer_off_minutes",
            },
        )

    def test_control_error_messages(self) -> None:
        api, _, _ = self.make_api()
        cases = [
            ("mode", {"mode": True}, "invalid mode"),
            ("mode", {"mode": 99}, "invalid mode"),
            ("mode", {"mode": "invalid"}, "invalid mode"),
            ("mode", {"mode": "cool", "fan": True}, "invalid fan"),
            ("mode", {"mode": "cool", "fan": 99}, "invalid fan"),
            ("mode", {"mode": "cool", "fan": "invalid"}, "invalid fan"),
            ("mode", {"mode": "cool", "flags": True}, "invalid flags"),
            ("mode", {"mode": "cool", "flags": 300}, "invalid flags"),
            (
                "mode",
                {"mode": "cool", "temperature": "warm"},
                "invalid temperature",
            ),
            ("temperature", {"temperature": True}, "invalid temperature"),
            ("fan", {"fan": True}, "invalid fan"),
            ("fan", {"fan": 99}, "invalid fan"),
        ]

        for action, payload, message in cases:
            with self.subTest(action=action, payload=payload):
                response, data = self.call(
                    api,
                    "POST",
                    f"/kits/office/{action}",
                    payload=payload,
                )
                self.assertEqual(response.status, 400)
                self.assertEqual(data["error"], message)

    def test_json_error_messages(self) -> None:
        api, _, _ = self.make_api()
        headers = {
            "Authorization": f"Bearer {TOKEN}",
            "Content-Type": "application/json",
        }

        response = api.handle("POST", "/kits/office/on", headers, b"{bad")
        self.assertEqual(response.status, 400)
        self.assertEqual(json.loads(response.body)["error"], "invalid JSON")

        response = api.handle("POST", "/kits/office/on", headers, b"[]")
        self.assertEqual(response.status, 400)
        self.assertEqual(
            json.loads(response.body)["error"],
            "JSON body must be an object",
        )

    def test_method_is_case_insensitive(self) -> None:
        api, _, _ = self.make_api()

        response = api.handle(
            "get",
            "/kits",
            {"Authorization": f"Bearer {TOKEN}"},
            b"",
        )

        self.assertEqual(response.status, 200)

    def test_codec_error_messages(self) -> None:
        api, _, _ = self.make_api()
        cases = [
            ({"codec": True}, "codec must be an integer"),
            ({"codec": 300}, "codec must be in 0..255"),
            ({"codec": 50, "sensor": True}, "sensor must be an integer"),
            ({"codec": 50, "sensor": 300}, "sensor must be in 0..255"),
        ]

        for payload, message in cases:
            with self.subTest(payload=payload):
                response, data = self.call(
                    api,
                    "POST",
                    "/kits/office/codec",
                    payload=payload,
                )
                self.assertEqual(response.status, 400)
                self.assertEqual(data["error"], message)


if __name__ == "__main__":
    unittest.main()
