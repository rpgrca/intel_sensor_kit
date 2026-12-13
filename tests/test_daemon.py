"""Unit tests for daemon configuration and the tick/history loop."""

from __future__ import annotations

import errno
import json
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import MagicMock, patch

from intel_sensor_kit import protocol
from intel_sensor_kit.agent import Agent, KitConfig, KitState
from intel_sensor_kit.daemon import (
    EXIT_BIND_FAILED,
    EXIT_CONFIG_FAILED,
    Daemon,
    DaemonConfig,
    build_runtime,
    load_config,
    main,
)
from intel_sensor_kit.history import HistoryRecord, HistoryStore
from intel_sensor_kit.server import ServerBindError
from tests.helpers import FakeTransport, debug_packet, status_packet

CONFIG = {
    "api_token": "secret",
    "db_path": "history.sqlite3",
    "http": {"host": "127.0.0.1", "port": 8787},
    "tick_interval": 1.0,
    "kits": [
        {
            "name": "office",
            "host": "192.168.1.50",
            "mac": "ac:cf:23:77:fb:fe",
        },
        {
            "name": "kitchen",
            "host": "192.168.1.51",
            "mac": "ac:cf:23:77:e6:5e",
            "poll_interval": 10.0,
            "subscribe_interval": 60.0,
            "offline_after": 20.0,
            "ir_interval": 120.0,
            "sample_interval": 120.0,
        },
    ],
}

STATUS = protocol.Status(
    mode=protocol.MODE_COOL,
    fan=protocol.FAN_MEDIUM,
    flags=0x10,
    measured_temperature=24.3,
    target_temperature=24.0,
    timer_on_minutes=0,
    timer_off_minutes=0,
)


class ConfigTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def write(self, data: object) -> Path:
        path = Path(self.tmp.name) / "config.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def test_load_config(self) -> None:
        config = load_config(self.write(CONFIG))

        self.assertIsInstance(config, DaemonConfig)
        self.assertEqual(config.api_token, "secret")
        self.assertEqual(config.db_path, "history.sqlite3")
        self.assertEqual(config.http_host, "127.0.0.1")
        self.assertEqual(config.http_port, 8787)
        self.assertEqual(config.tick_interval, 1.0)
        self.assertEqual(len(config.kits), 2)
        self.assertEqual(config.kits[0].name, "office")
        self.assertEqual(config.kits[0].host, "192.168.1.50")
        self.assertEqual(config.kits[1].poll_interval, 10.0)
        self.assertEqual(config.kits[1].subscribe_interval, 60.0)
        self.assertEqual(config.kits[1].offline_after, 20.0)
        self.assertEqual(config.kits[1].ir_interval, 120.0)
        self.assertEqual(config.kits[1].sample_interval, 120.0)

    def test_load_config_defaults(self) -> None:
        config = load_config(
            self.write(
                {
                    "kits": [
                        {
                            "name": "office",
                            "host": "192.168.1.50",
                            "mac": "ac:cf:23:77:fb:fe",
                        }
                    ]
                }
            )
        )

        self.assertIsNone(config.api_token)
        self.assertEqual(config.db_path, "intel_sensor_kit.sqlite3")
        self.assertEqual(config.http_host, "127.0.0.1")
        self.assertEqual(config.http_port, 8787)
        self.assertEqual(config.tick_interval, 1.0)
        self.assertEqual(config.kits[0].poll_interval, 5.0)
        self.assertEqual(config.kits[0].subscribe_interval, 120.0)
        self.assertEqual(config.kits[0].offline_after, 15.0)
        self.assertEqual(config.kits[0].ir_interval, 60.0)
        self.assertEqual(config.kits[0].battery_low_mv, 3500)
        self.assertEqual(config.kits[0].sample_interval, 60.0)

    def test_load_config_requires_kits(self) -> None:
        with self.assertRaises(ValueError):
            load_config(self.write({}))

    def test_load_config_rejects_duplicate_names(self) -> None:
        data = dict(CONFIG)
        data["kits"] = [CONFIG["kits"][0], CONFIG["kits"][0]]
        with self.assertRaises(ValueError):
            load_config(self.write(data))

    def test_load_config_rejects_missing_kit_fields(self) -> None:
        data = {"kits": [{"name": "office"}]}
        with self.assertRaises(ValueError):
            load_config(self.write(data))

    def test_load_config_rejects_invalid_json(self) -> None:
        path = Path(self.tmp.name) / "broken.json"
        path.write_text("{not-json", encoding="utf-8")
        with self.assertRaises(ValueError):
            load_config(path)

    def test_load_config_rejects_non_object_root(self) -> None:
        with self.assertRaisesRegex(TypeError, "configuration root must be an object"):
            load_config(self.write([]))

    def test_load_config_rejects_non_object_kit(self) -> None:
        with self.assertRaisesRegex(TypeError, "kit #0 must be an object"):
            load_config(self.write({"kits": ["office"]}))

    def test_load_config_rejects_non_object_http(self) -> None:
        data = dict(CONFIG)
        data["http"] = "127.0.0.1"
        with self.assertRaisesRegex(TypeError, "'http' must be an object"):
            load_config(self.write(data))

    def test_load_config_rejects_bad_api_token(self) -> None:
        data = dict(CONFIG)
        data["api_token"] = 123
        with self.assertRaisesRegex(ValueError, "'api_token' must be a string"):
            load_config(self.write(data))

    def test_load_config_rejects_non_positive_tick_interval(self) -> None:
        data = dict(CONFIG)
        data["tick_interval"] = 0
        with self.assertRaisesRegex(ValueError, "'tick_interval' must be positive"):
            load_config(self.write(data))

    def test_load_config_required_field_message(self) -> None:
        with self.assertRaisesRegex(
            ValueError,
            r"kit #0 is missing a non-empty 'name'",
        ):
            load_config(self.write({"kits": [{"host": "h", "mac": "m"}]}))

    def test_load_config_invalid_json_message(self) -> None:
        path = Path(self.tmp.name) / "broken.json"
        path.write_text("{not-json", encoding="utf-8")

        with self.assertRaisesRegex(ValueError, "invalid JSON in"):
            load_config(path)

    def test_load_config_custom_kit_options(self) -> None:
        config = load_config(
            self.write(
                {
                    "kits": [
                        {
                            "name": "office",
                            "host": "192.168.1.50",
                            "mac": "ac:cf:23:77:fb:fe",
                            "ir_interval": 30.0,
                            "battery_low_mv": 3300,
                        }
                    ]
                }
            )
        )

        self.assertEqual(config.kits[0].ir_interval, 30.0)
        self.assertEqual(config.kits[0].battery_low_mv, 3300)


class StubAgent:
    def __init__(self) -> None:
        self.states: dict[str, KitState] = {}
        self.ticks: list[float | None] = []
        self.enumerations = 0
        self.ir_queries: list[str] = []
        self.closed = False

    def tick(self, now: float | None = None) -> None:
        self.ticks.append(now)

    def enumerate_all(self) -> int:
        self.enumerations += 1
        return len(self.states)

    def query_ir(self, name: str) -> bool:
        self.ir_queries.append(name)
        return True

    def close(self) -> None:
        self.closed = True


class StubHistory:
    def __init__(self) -> None:
        self.records: list[tuple[str, float, bool]] = []
        self.closed = False

    def record(
        self,
        kit: str,
        status: protocol.Status,
        *,
        timestamp: float,
        online: bool = True,
    ) -> None:
        self.records.append((kit, timestamp, online))

    def close(self) -> None:
        self.closed = True


class StubEventBus:
    def __init__(self) -> None:
        self.events: list[dict[str, object]] = []

    def publish(self, event: dict[str, object]) -> None:
        self.events.append(event)


def state(
    name: str,
    *,
    status: protocol.Status | None = STATUS,
    online: bool = True,
    sample_interval: float = 60.0,
    ir_interval: float = 60.0,
    ir_status: protocol.IRStatus | None = None,
) -> KitState:
    return KitState(
        config=KitConfig(
            name=name,
            host="192.168.1.50",
            mac="ac:cf:23:77:fb:fe",
            sample_interval=sample_interval,
            ir_interval=ir_interval,
        ),
        status=status,
        ir_status=ir_status,
        online=online,
    )


class DaemonTests(unittest.TestCase):
    def test_cloud_logs_are_persisted(self) -> None:
        host = "192.168.1.50"
        mac = bytes.fromhex("aabbccddeeff")
        agent = Agent(
            [KitConfig(name="office", host=host, mac=mac)],
            transport=FakeTransport(),
            clock=lambda: 10.0,
            wall_clock=lambda: 123.0,
        )
        history = HistoryStore(":memory:")
        try:
            Daemon(
                agent,
                history,
                clock=lambda: 10.0,
                wall_clock=lambda: 123.0,
            )
            packet = debug_packet("BLE NAK [41]", source_mac=mac)
            agent.handle_packet(packet, (host, 20911))
            rows = history.recent_logs("office")
        finally:
            history.close()

        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row.kit, "office")
        self.assertEqual(row.source_ip, host)
        self.assertEqual(row.source_mac, protocol.format_mac(mac))
        self.assertEqual(row.command, protocol.CMD_DEBUG)
        self.assertEqual(row.subcommand, ord("B"))
        self.assertEqual(row.kind, "debug")
        self.assertEqual(row.text, "BLE NAK [41]")
        self.assertEqual(row.raw_hex, packet.hex())
        self.assertEqual(row.timestamp, 123.0)

    def test_cloud_logs_cover_key_time_and_unknown_sender(self) -> None:
        host = "192.168.1.50"
        mac = bytes.fromhex("aabbccddeeff")
        unknown = bytes.fromhex("aabbccddee99")
        agent = Agent(
            [KitConfig(name="office", host=host, mac=mac)],
            transport=FakeTransport(),
            clock=lambda: 10.0,
            wall_clock=lambda: 123.0,
        )
        history = HistoryStore(":memory:")
        try:
            Daemon(
                agent,
                history,
                clock=lambda: 10.0,
                wall_clock=lambda: 123.0,
            )
            key = protocol.build_header(
                protocol.MAC_NONE,
                1,
                protocol.CMD_JOIN,
                source_mac=mac,
            ) + bytes([protocol.JOIN_KEY_REQUEST])
            time_sync = protocol.build_header(
                protocol.MAC_NONE,
                2,
                protocol.CMD_TIME_SYNC,
                source_mac=mac,
            ) + b"\x01\x00\x00\x00\x00"
            unknown_packet = debug_packet(
                "unknown sender",
                source_mac=unknown,
            )
            status = status_packet(source_mac=mac)

            agent.handle_packet(key, (host, 20911))
            agent.handle_packet(time_sync, (host, 20911))
            agent.handle_packet(unknown_packet, ("10.0.0.9", 20911))
            agent.handle_packet(status, (host, 20911))
            rows = history.recent_logs()
        finally:
            history.close()

        self.assertEqual(len(rows), 3)
        by_kind = {row.kind: row for row in rows}
        self.assertEqual(
            by_kind["key_request"].command,
            protocol.CMD_JOIN,
        )
        self.assertEqual(
            by_kind["key_request"].subcommand,
            protocol.JOIN_KEY_REQUEST,
        )
        self.assertIsNone(by_kind["key_request"].text)
        self.assertEqual(
            by_kind["time_sync"].command,
            protocol.CMD_TIME_SYNC,
        )
        self.assertEqual(by_kind["time_sync"].subcommand, 1)
        self.assertIsNone(by_kind["time_sync"].text)
        self.assertIsNone(by_kind["debug"].kit)
        self.assertEqual(by_kind["debug"].source_ip, "10.0.0.9")
        self.assertEqual(
            by_kind["debug"].source_mac,
            protocol.format_mac(unknown),
        )

    def test_tick_records_first_status(self) -> None:
        agent = StubAgent()
        agent.states["office"] = state("office")
        history = StubHistory()
        daemon = Daemon(agent, history, clock=lambda: 10.0, wall_clock=lambda: 10.0)

        daemon.tick_once()

        self.assertEqual(agent.ticks, [10.0])
        self.assertEqual(history.records, [("office", 10.0, True)])

    def test_tick_enumerates_only_on_first_tick(self) -> None:
        agent = StubAgent()
        agent.states["office"] = state("office")
        history = StubHistory()
        daemon = Daemon(agent, history, clock=lambda: 10.0, wall_clock=lambda: 1000.0)

        daemon.tick_once()
        daemon.tick_once()

        self.assertEqual(agent.enumerations, 1)

    def test_tick_queries_ir_on_first_tick_and_interval(self) -> None:
        now = {"value": 10.0}
        agent = StubAgent()
        agent.states["office"] = state("office")
        history = StubHistory()
        daemon = Daemon(
            agent,
            history,
            clock=lambda: now["value"],
            wall_clock=lambda: 1000.0,
        )

        daemon.tick_once()
        self.assertEqual(agent.ir_queries, ["office"])

        now["value"] = 69.9
        daemon.tick_once()
        self.assertEqual(agent.ir_queries, ["office"])

        now["value"] = 70.0
        daemon.tick_once()
        self.assertEqual(agent.ir_queries, ["office", "office"])

        now["value"] = 70.1
        daemon.tick_once()
        self.assertEqual(agent.ir_queries, ["office", "office"])

    def test_tick_uses_explicit_now_instead_of_clock(self) -> None:
        agent = StubAgent()
        agent.states["office"] = state("office")
        daemon = Daemon(
            agent,
            StubHistory(),
            clock=lambda: 999.0,
            wall_clock=lambda: 1000.0,
        )

        daemon.tick_once(now=42.0)

        self.assertEqual(agent.ticks, [42.0])

    def test_tick_queries_missing_ir_unit_faster(self) -> None:
        now = {"value": 10.0}
        agent = StubAgent()
        agent.states["office"] = state(
            "office",
            status=None,
            ir_status=protocol.IRStatus(
                rssi=129,
                battery=0,
                ir_mac="fe:46:10:3e:8b:aa",
            ),
        )
        history = StubHistory()
        daemon = Daemon(
            agent,
            history,
            clock=lambda: now["value"],
            wall_clock=lambda: 1000.0,
        )

        daemon.tick_once()
        self.assertEqual(agent.ir_queries, ["office"])

        now["value"] = 24.9
        daemon.tick_once()
        self.assertEqual(agent.ir_queries, ["office"])

        now["value"] = 25.1
        daemon.tick_once()
        self.assertEqual(agent.ir_queries, ["office", "office"])

    def test_tick_publishes_ir_status_changes(self) -> None:
        agent = StubAgent()
        agent.states["office"] = state(
            "office",
            status=None,
            ir_status=protocol.IRStatus(
                rssi=71,
                battery=3723,
                ir_mac="fe:46:10:3e:8b:aa",
            ),
        )
        history = StubHistory()
        events = StubEventBus()
        daemon = Daemon(
            agent,
            history,
            clock=lambda: 10.0,
            wall_clock=lambda: 1000.0,
            event_bus=events,
        )

        daemon.tick_once()
        self.assertEqual(len(events.events), 1)

        agent.states["office"].ir_status = protocol.IRStatus(
            rssi=129,
            battery=0,
            ir_mac="fe:46:10:3e:8b:aa",
        )
        daemon.tick_once()

        self.assertEqual(len(events.events), 2)
        self.assertEqual(events.events[-1]["kit"], "office")

    def test_tick_publishes_setup_changes(self) -> None:
        agent = StubAgent()
        agent.states["office"] = state("office", status=None)
        history = StubHistory()
        events = StubEventBus()
        daemon = Daemon(
            agent,
            history,
            clock=lambda: 10.0,
            wall_clock=lambda: 1000.0,
            event_bus=events,
        )

        daemon.tick_once()
        self.assertEqual(events.events, [])

        agent.states["office"].detected_codec = 60
        daemon.tick_once()

        self.assertEqual(len(events.events), 1)
        self.assertEqual(events.events[-1]["kit"], "office")

    def test_tick_publishes_status_changes(self) -> None:
        agent = StubAgent()
        agent.states["office"] = state("office")
        history = StubHistory()
        events = StubEventBus()
        daemon = Daemon(
            agent,
            history,
            clock=lambda: 10.0,
            wall_clock=lambda: 1000.0,
            event_bus=events,
        )

        daemon.tick_once()
        self.assertEqual(
            events.events,
            [{"type": "update", "kit": "office", "timestamp": 1000.0}],
        )

        daemon.tick_once()
        self.assertEqual(len(events.events), 1)

        agent.states["office"].status = protocol.Status(
            mode=protocol.MODE_OFF,
            fan=protocol.FAN_LOW,
            flags=0x00,
            measured_temperature=24.3,
            target_temperature=24.0,
            timer_on_minutes=0,
            timer_off_minutes=0,
        )
        daemon.tick_once()
        self.assertEqual(len(events.events), 2)

    def test_tick_publishes_online_changes(self) -> None:
        agent = StubAgent()
        agent.states["office"] = state("office", online=True)
        history = StubHistory()
        events = StubEventBus()
        daemon = Daemon(
            agent,
            history,
            clock=lambda: 10.0,
            wall_clock=lambda: 1000.0,
            event_bus=events,
        )
        daemon.tick_once()

        agent.states["office"].online = False
        daemon.tick_once()

        self.assertEqual(len(events.events), 2)

    def test_tick_does_not_publish_without_status(self) -> None:
        agent = StubAgent()
        agent.states["office"] = state("office", status=None)
        history = StubHistory()
        events = StubEventBus()
        daemon = Daemon(agent, history, event_bus=events)

        daemon.tick_once()

        self.assertEqual(events.events, [])

    def test_tick_uses_wall_clock_for_history(self) -> None:
        agent = StubAgent()
        agent.states["office"] = state("office")
        history = StubHistory()
        daemon = Daemon(
            agent,
            history,
            clock=lambda: 10.0,
            wall_clock=lambda: 1000.0,
        )

        daemon.tick_once()

        self.assertEqual(history.records, [("office", 1000.0, True)])

    def test_tick_does_not_duplicate_unchanged_status(self) -> None:
        agent = StubAgent()
        agent.states["office"] = state("office")
        history = StubHistory()
        daemon = Daemon(agent, history, clock=lambda: 10.0, wall_clock=lambda: 10.0)

        daemon.tick_once()
        daemon.tick_once()

        self.assertEqual(len(history.records), 1)

    def test_tick_samples_periodically_without_changes(self) -> None:
        now = {"value": 0.0}
        agent = StubAgent()
        agent.states["office"] = state("office")
        history = StubHistory()
        daemon = Daemon(
            agent,
            history,
            clock=lambda: now["value"],
            wall_clock=lambda: 1000.0,
        )

        daemon.tick_once()
        self.assertEqual(len(history.records), 1)

        now["value"] = 59.0
        daemon.tick_once()
        self.assertEqual(len(history.records), 1)

        now["value"] = 60.0
        daemon.tick_once()
        self.assertEqual(len(history.records), 2)

    def test_tick_sampling_disabled_when_interval_is_zero(self) -> None:
        now = {"value": 0.0}
        agent = StubAgent()
        agent.states["office"] = state("office", sample_interval=0.0)
        history = StubHistory()
        daemon = Daemon(
            agent,
            history,
            clock=lambda: now["value"],
            wall_clock=lambda: 1000.0,
        )

        daemon.tick_once()
        now["value"] = 1000.0
        daemon.tick_once()

        self.assertEqual(len(history.records), 1)

    def test_tick_samples_do_not_publish_events(self) -> None:
        now = {"value": 0.0}
        agent = StubAgent()
        agent.states["office"] = state("office")
        history = StubHistory()
        events = StubEventBus()
        daemon = Daemon(
            agent,
            history,
            clock=lambda: now["value"],
            wall_clock=lambda: 1000.0,
            event_bus=events,
        )

        daemon.tick_once()
        now["value"] = 60.0
        daemon.tick_once()

        self.assertEqual(len(history.records), 2)
        self.assertEqual(len(events.events), 1)

    def test_tick_records_on_status_change(self) -> None:
        agent = StubAgent()
        agent.states["office"] = state("office")
        history = StubHistory()
        daemon = Daemon(agent, history, clock=lambda: 10.0, wall_clock=lambda: 10.0)
        daemon.tick_once()

        agent.states["office"].status = protocol.Status(
            mode=protocol.MODE_OFF,
            fan=protocol.FAN_LOW,
            flags=0x00,
            measured_temperature=24.3,
            target_temperature=24.0,
            timer_on_minutes=0,
            timer_off_minutes=0,
        )
        daemon.tick_once()

        self.assertEqual(len(history.records), 2)

    def test_tick_records_when_online_changes(self) -> None:
        agent = StubAgent()
        agent.states["office"] = state("office", online=True)
        history = StubHistory()
        daemon = Daemon(agent, history, clock=lambda: 10.0, wall_clock=lambda: 10.0)
        daemon.tick_once()

        agent.states["office"].online = False
        daemon.tick_once()

        self.assertEqual(history.records[-1], ("office", 10.0, False))

    def test_tick_skips_kits_without_status(self) -> None:
        agent = StubAgent()
        agent.states["office"] = state("office", status=None)
        history = StubHistory()
        daemon = Daemon(agent, history)

        daemon.tick_once()

        self.assertEqual(history.records, [])

    def test_run_ticks_and_sleeps(self) -> None:
        agent = StubAgent()
        history = StubHistory()
        sleeps: list[float] = []
        daemon = Daemon(
            agent,
            history,
            clock=lambda: 0.0,
            tick_interval=0.5,
            sleep=sleeps.append,
        )

        ticks = daemon.run(max_ticks=3)

        self.assertEqual(ticks, 3)
        self.assertEqual(len(agent.ticks), 3)
        self.assertEqual(sleeps, [0.5, 0.5])

    def test_run_can_stop_early(self) -> None:
        agent = StubAgent()
        history = StubHistory()
        daemon = Daemon(agent, history, sleep=lambda _: None)

        class StopAfterOne:
            def __init__(self) -> None:
                self.calls = 0

            def is_set(self) -> bool:
                self.calls += 1
                return self.calls > 1

        ticks = daemon.run(stop_event=StopAfterOne())

        self.assertEqual(ticks, 1)

    def test_close_closes_history_and_agent(self) -> None:
        agent = StubAgent()
        history = StubHistory()
        daemon = Daemon(agent, history)

        daemon.close()

        self.assertTrue(agent.closed)
        self.assertTrue(history.closed)

    @patch("intel_sensor_kit.daemon.EventBus")
    @patch("intel_sensor_kit.daemon.make_server")
    @patch("intel_sensor_kit.daemon.Api")
    @patch("intel_sensor_kit.daemon.Daemon")
    @patch("intel_sensor_kit.daemon.HistoryStore")
    @patch("intel_sensor_kit.daemon.Agent")
    def test_build_runtime_wires_components(
        self,
        agent_cls: MagicMock,
        history_cls: MagicMock,
        daemon_cls: MagicMock,
        api_cls: MagicMock,
        make_server_fn: MagicMock,
        event_bus_cls: MagicMock,
    ) -> None:
        config = DaemonConfig(
            kits=(KitConfig(name="office", host="192.168.1.50", mac="ac:cf:23:77:fb:fe"),),
            api_token="secret",
            db_path=":memory:",
            http_host="127.0.0.1",
            http_port=9999,
            tick_interval=0.5,
        )

        daemon_obj, api_obj, server_obj = build_runtime(config)

        agent_cls.assert_called_once_with(config.kits)
        history_cls.assert_called_once_with(":memory:")
        daemon_cls.assert_called_once_with(
            agent_cls.return_value,
            history_cls.return_value,
            tick_interval=0.5,
            event_bus=event_bus_cls.return_value,
        )
        api_cls.assert_called_once_with(
            agent_cls.return_value,
            history_cls.return_value,
            token="secret",
            event_bus=event_bus_cls.return_value,
        )
        make_server_fn.assert_called_once_with(api_cls.return_value, "127.0.0.1", 9999)
        self.assertIs(daemon_obj, daemon_cls.return_value)
        self.assertIs(api_obj, api_cls.return_value)
        self.assertIs(server_obj, make_server_fn.return_value)

    def test_main_wires_daemon_server_and_cleanup(self) -> None:
        config = DaemonConfig(
            kits=(KitConfig(name="office", host="192.168.1.50", mac="ac:cf:23:77:fb:fe"),),
            http_port=9999,
        )
        fake_daemon = MagicMock()
        fake_api = MagicMock()
        fake_server = MagicMock()

        with (
            patch("intel_sensor_kit.daemon.load_config", return_value=config) as load,
            patch(
                "intel_sensor_kit.daemon.build_runtime",
                return_value=(fake_daemon, fake_api, fake_server),
            ) as build,
            patch("intel_sensor_kit.daemon.threading.Thread") as thread_cls,
            patch("intel_sensor_kit.daemon.threading.Event") as event_cls,
            redirect_stdout(StringIO()),
        ):
            thread = thread_cls.return_value
            event = event_cls.return_value
            result = main(["--config", "config.json"])

        self.assertEqual(result, 0)
        load.assert_called_once_with("config.json")
        build.assert_called_once_with(config)
        thread_cls.assert_called_once()
        self.assertIs(thread_cls.call_args.kwargs["target"], fake_daemon.run)
        self.assertIs(thread_cls.call_args.kwargs["kwargs"]["stop_event"], event)
        thread.start.assert_called_once_with()
        fake_server.serve_forever.assert_called_once_with()
        event.set.assert_called_once_with()
        thread.join.assert_called_once_with(timeout=5)
        fake_server.server_close.assert_called_once_with()
        fake_daemon.close.assert_called_once_with()

    def test_main_reports_busy_address_without_traceback(self) -> None:
        config = DaemonConfig(
            kits=(KitConfig(name="office", host="192.168.1.50", mac="ac:cf:23:77:fb:fe"),),
            http_host="127.0.0.1",
            http_port=8787,
        )
        bind_error = ServerBindError(
            "127.0.0.1",
            8787,
            OSError(errno.EADDRINUSE, "Address already in use"),
        )
        stderr = StringIO()

        with (
            patch("intel_sensor_kit.daemon.load_config", return_value=config),
            patch("intel_sensor_kit.daemon.build_runtime", side_effect=bind_error),
            redirect_stderr(stderr),
        ):
            result = main(["--config", "config.json"])

        self.assertEqual(result, EXIT_BIND_FAILED)
        message = stderr.getvalue()
        self.assertIn("cannot bind to 127.0.0.1:8787", message)
        self.assertIn("already in use", message.lower())
        self.assertIn("another daemon", message.lower())
        self.assertNotIn("Traceback", message)

    def test_main_reports_other_bind_errors_without_daemon_hint(self) -> None:
        config = DaemonConfig(
            kits=(KitConfig(name="office", host="192.168.1.50", mac="ac:cf:23:77:fb:fe"),),
            http_host="127.0.0.1",
            http_port=80,
        )
        bind_error = ServerBindError(
            "127.0.0.1",
            80,
            OSError(errno.EACCES, "Permission denied"),
        )
        stderr = StringIO()

        with (
            patch("intel_sensor_kit.daemon.load_config", return_value=config),
            patch("intel_sensor_kit.daemon.build_runtime", side_effect=bind_error),
            redirect_stderr(stderr),
        ):
            result = main(["--config", "config.json"])

        self.assertEqual(result, EXIT_BIND_FAILED)
        message = stderr.getvalue()
        self.assertIn("cannot bind to 127.0.0.1:80", message)
        self.assertIn("permission denied", message.lower())
        self.assertNotIn("another daemon", message.lower())

    def test_main_reports_missing_config_without_traceback(self) -> None:
        stderr = StringIO()

        with (
            patch(
                "intel_sensor_kit.daemon.load_config",
                side_effect=FileNotFoundError("missing.json"),
            ) as load,
            redirect_stderr(stderr),
        ):
            result = main(["--config", "missing.json"])

        self.assertEqual(result, EXIT_CONFIG_FAILED)
        load.assert_called_once_with("missing.json")
        message = stderr.getvalue()
        self.assertIn("cannot load config missing.json", message)
        self.assertNotIn("Traceback", message)

    def test_main_reports_real_missing_config_file(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "missing.json"
            stderr = StringIO()

            with redirect_stderr(stderr):
                result = main(["--config", str(path)])

        self.assertEqual(result, EXIT_CONFIG_FAILED)
        message = stderr.getvalue()
        self.assertIn(f"cannot load config {path}", message)
        self.assertNotIn("Traceback", message)

    def test_main_reports_invalid_config_without_traceback(self) -> None:
        stderr = StringIO()

        with (
            patch(
                "intel_sensor_kit.daemon.load_config",
                side_effect=ValueError("kits are invalid"),
            ),
            redirect_stderr(stderr),
        ):
            result = main(["--config", "config.json"])

        self.assertEqual(result, EXIT_CONFIG_FAILED)
        message = stderr.getvalue()
        self.assertIn("cannot load config config.json", message)
        self.assertIn("kits are invalid", message)
        self.assertNotIn("Traceback", message)

    def test_main_reports_startup_oserror(self) -> None:
        stderr = StringIO()
        config = DaemonConfig(
            kits=(KitConfig(name="office", host="192.168.1.50", mac="ac:cf:23:77:fb:fe"),)
        )

        with (
            patch("intel_sensor_kit.daemon.load_config", return_value=config),
            patch(
                "intel_sensor_kit.daemon.build_runtime",
                side_effect=OSError(errno.EADDRINUSE, "Address already in use"),
            ),
            redirect_stderr(stderr),
        ):
            result = main(["--config", "config.json"])

        self.assertEqual(result, EXIT_BIND_FAILED)
        message = stderr.getvalue()
        self.assertIn("startup failed", message)
        self.assertIn("UDP port 20911", message)
        self.assertNotIn("Traceback", message)

    def test_main_reports_database_startup_error(self) -> None:
        stderr = StringIO()
        config = DaemonConfig(
            kits=(KitConfig(name="office", host="192.168.1.50", mac="ac:cf:23:77:fb:fe"),)
        )

        with (
            patch("intel_sensor_kit.daemon.load_config", return_value=config),
            patch(
                "intel_sensor_kit.daemon.build_runtime",
                side_effect=sqlite3.OperationalError(
                    "unable to open database file"
                ),
            ),
            redirect_stderr(stderr),
        ):
            result = main(["--config", "config.json"])

        self.assertEqual(result, EXIT_BIND_FAILED)
        message = stderr.getvalue()
        self.assertIn("startup failed", message)
        self.assertIn("unable to open database file", message)
        self.assertIn("db_path", message)
        self.assertNotIn("Traceback", message)

    def test_main_reports_invalid_agent_config(self) -> None:
        stderr = StringIO()
        config = DaemonConfig(
            kits=(KitConfig(name="office", host="192.168.1.50", mac="ac:cf:23:77:fb:fe"),)
        )

        with (
            patch("intel_sensor_kit.daemon.load_config", return_value=config),
            patch(
                "intel_sensor_kit.daemon.build_runtime",
                side_effect=ValueError("invalid MAC"),
            ),
            redirect_stderr(stderr),
        ):
            result = main(["--config", "config.json"])

        self.assertEqual(result, EXIT_CONFIG_FAILED)
        message = stderr.getvalue()
        self.assertIn("invalid configuration", message)
        self.assertIn("invalid MAC", message)
        self.assertNotIn("Traceback", message)

    def test_build_runtime_closes_resources_when_bind_fails(self) -> None:
        config = DaemonConfig(
            kits=(KitConfig(name="office", host="192.168.1.50", mac="ac:cf:23:77:fb:fe"),)
        )
        bind_error = ServerBindError(
            "127.0.0.1",
            8787,
            OSError(errno.EADDRINUSE, "Address already in use"),
        )

        with (
            patch("intel_sensor_kit.daemon.Agent") as agent_cls,
            patch("intel_sensor_kit.daemon.HistoryStore") as history_cls,
            patch("intel_sensor_kit.daemon.EventBus"),
            patch("intel_sensor_kit.daemon.Daemon"),
            patch("intel_sensor_kit.daemon.Api"),
            patch("intel_sensor_kit.daemon.make_server", side_effect=bind_error),
            self.assertRaises(ServerBindError),
        ):
            build_runtime(config)

        history_cls.return_value.close.assert_called_once_with()
        agent_cls.return_value.close.assert_called_once_with()

    def test_build_runtime_uses_defaults(self) -> None:
        config = DaemonConfig(
            kits=(KitConfig(name="office", host="192.168.1.50", mac="ac:cf:23:77:fb:fe"),)
        )
        with (
            patch("intel_sensor_kit.daemon.Agent") as agent_cls,
            patch("intel_sensor_kit.daemon.HistoryStore") as history_cls,
            patch("intel_sensor_kit.daemon.Daemon") as daemon_cls,
            patch("intel_sensor_kit.daemon.Api") as api_cls,
            patch("intel_sensor_kit.daemon.EventBus") as event_bus_cls,
            patch("intel_sensor_kit.daemon.make_server") as make_server_fn,
        ):
            build_runtime(config)

        history_cls.assert_called_once_with("intel_sensor_kit.sqlite3")
        daemon_cls.assert_called_once_with(
            agent_cls.return_value,
            history_cls.return_value,
            tick_interval=1.0,
            event_bus=event_bus_cls.return_value,
        )
        api_cls.assert_called_once_with(
            agent_cls.return_value,
            history_cls.return_value,
            token=None,
            event_bus=event_bus_cls.return_value,
        )
        make_server_fn.assert_called_once_with(api_cls.return_value, "127.0.0.1", 8787)

    def test_history_record_shape_is_compatible(self) -> None:
        record = HistoryRecord(
            timestamp=1.0,
            kit="office",
            online=True,
            mode=1,
            fan=2,
            flags=0,
            measured_temperature=24.3,
            target_temperature=24.0,
            timer_on_minutes=0,
            timer_off_minutes=0,
        )
        self.assertEqual(record.kit, "office")


if __name__ == "__main__":
    unittest.main()
