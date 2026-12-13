"""Unit tests for the multi-kit agent/state layer."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from intel_sensor_kit import protocol
from intel_sensor_kit.agent import Agent, KitConfig
from tests.helpers import (
    HOST,
    HOST2,
    MAC,
    MAC2,
    FakeTransport,
    codec_packet,
    debug_packet,
    enum_packet,
    ir_status_packet,
    status_packet,
)


class Clock:
    def __init__(self, now: float = 0.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


def config(
    *,
    name: str = "office",
    host: str = HOST,
    mac: bytes = MAC,
    poll_interval: float = 5.0,
    subscribe_interval: float = 120.0,
    offline_after: float = 15.0,
) -> KitConfig:
    return KitConfig(
        name=name,
        host=host,
        mac=mac,
        poll_interval=poll_interval,
        subscribe_interval=subscribe_interval,
        offline_after=offline_after,
    )


def commands(transport: FakeTransport) -> list[tuple[int, int | None]]:
    return [
        (packet[16], packet[17] if packet[16] == protocol.CMD_JOIN else None)
        for packet, _ in transport.sent
    ]


class AgentTickTests(unittest.TestCase):
    def test_tick_sends_subscribe_and_poll(self) -> None:
        transport = FakeTransport()
        agent = Agent([config()], transport=transport, clock=Clock(0.0))

        agent.tick()

        self.assertEqual(
            commands(transport),
            [
                (protocol.CMD_JOIN, protocol.JOIN_SUBSCRIBE),
                (protocol.CMD_POLL, None),
            ],
        )
        state = agent.states["office"]
        self.assertEqual(state.last_subscribe, 0.0)
        self.assertEqual(state.last_poll, 0.0)

    def test_subscription_renews_at_interval(self) -> None:
        clock = Clock(0.0)
        transport = FakeTransport()
        agent = Agent([config()], transport=transport, clock=clock)

        agent.tick()
        clock.now = 119.0
        agent.tick()
        clock.now = 120.1
        agent.tick()

        joins = [cmd for cmd in commands(transport) if cmd[0] == protocol.CMD_JOIN]
        self.assertEqual(len(joins), 2)

    def test_poll_is_skipped_when_status_is_recent(self) -> None:
        clock = Clock(0.0)
        transport = FakeTransport()
        agent = Agent([config()], transport=transport, clock=clock)

        agent.tick()
        agent.handle_packet(status_packet(), (HOST, 20910), now=0.5)
        clock.now = 1.0
        agent.tick()
        polls_before = sum(1 for cmd in commands(transport) if cmd[0] == protocol.CMD_POLL)
        self.assertEqual(polls_before, 1)

        clock.now = 6.0
        agent.tick()
        polls_after = sum(1 for cmd in commands(transport) if cmd[0] == protocol.CMD_POLL)
        self.assertEqual(polls_after, 2)

    def test_send_failure_marks_offline_and_retries_later(self) -> None:
        clock = Clock(0.0)
        transport = FakeTransport(fail_send=True)
        agent = Agent([config()], transport=transport, clock=clock)

        agent.tick()

        state = agent.states["office"]
        self.assertFalse(state.online)
        self.assertEqual(state.failures, 1)
        self.assertIn("send failed", state.last_error or "")

        transport.fail_send = False
        clock.now = 121.0
        agent.tick()

        self.assertGreaterEqual(len(transport.sent), 1)


class AgentPacketTests(unittest.TestCase):
    def test_status_updates_state_and_callback(self) -> None:
        transport = FakeTransport()
        updates = []
        agent = Agent(
            [config()],
            transport=transport,
            clock=Clock(0.0),
            on_update=updates.append,
        )

        agent.handle_packet(
            status_packet(mode=protocol.MODE_COOL, fan=protocol.FAN_MEDIUM, target=24.0),
            (HOST, 20910),
            now=1.0,
        )

        state = agent.states["office"]
        self.assertIsNotNone(state.status)
        assert state.status is not None
        self.assertEqual(state.status.mode, protocol.MODE_COOL)
        self.assertEqual(state.status.fan, protocol.FAN_MEDIUM)
        self.assertTrue(state.online)
        self.assertEqual(state.last_seen, 1.0)
        self.assertEqual(len(updates), 1)

    def test_status_from_unknown_mac_is_ignored(self) -> None:
        transport = FakeTransport()
        updates = []
        agent = Agent(
            [config()],
            transport=transport,
            clock=Clock(0.0),
            on_update=updates.append,
        )

        agent.handle_packet(status_packet(source_mac=MAC2), (HOST2, 20910), now=1.0)

        state = agent.states["office"]
        self.assertIsNone(state.status)
        self.assertFalse(state.online)
        self.assertEqual(updates, [])

    def test_packet_from_known_mac_on_another_host_uses_mac(self) -> None:
        agent = Agent([config()], transport=FakeTransport(), clock=Clock(0.0))

        agent.handle_packet(
            status_packet(source_mac=MAC),
            (HOST2, 20910),
            now=1.0,
        )

        state = agent.states["office"]
        self.assertIsNotNone(state.status)
        self.assertTrue(state.online)

    def test_packet_from_known_host_uses_host_fallback(self) -> None:
        agent = Agent([config()], transport=FakeTransport(), clock=Clock(0.0))

        agent.handle_packet(
            status_packet(source_mac=MAC2),
            (HOST, 20910),
            now=1.0,
        )

        state = agent.states["office"]
        self.assertIsNotNone(state.status)
        self.assertTrue(state.online)

    def test_enumeration_updates_model_and_firmware(self) -> None:
        agent = Agent([config()], transport=FakeTransport(), clock=Clock(0.0))

        agent.handle_packet(enum_packet(), (HOST, 20910), now=1.0)

        state = agent.states["office"]
        self.assertEqual(state.model, "HPA-4911")
        self.assertEqual(state.firmware, "1.0.0.17")
        self.assertTrue(state.online)

    def test_ir_status_updates_state(self) -> None:
        agent = Agent(
            [config()],
            transport=FakeTransport(),
            clock=Clock(0.0),
            wall_clock=Clock(123.0),
        )

        agent.handle_packet(ir_status_packet(), (HOST, 20910), now=1.0)

        state = agent.states["office"]
        self.assertIsNotNone(state.ir_status)
        assert state.ir_status is not None
        self.assertEqual(state.ir_status.rssi, 71)
        self.assertEqual(state.ir_status.battery, 3723)
        self.assertEqual(state.ir_status_at, 123.0)

    def test_codec_notification_updates_state(self) -> None:
        updates = []
        agent = Agent(
            [config()],
            transport=FakeTransport(),
            clock=Clock(0.0),
            wall_clock=Clock(321.0),
            on_update=updates.append,
        )

        agent.handle_packet(codec_packet(codec=60), (HOST, 20910), now=1.0)

        state = agent.states["office"]
        self.assertEqual(state.detected_codec, 60)
        self.assertEqual(state.detected_codec_at, 321.0)
        self.assertEqual(len(updates), 1)

    def test_debug_learn_mode_updates_state(self) -> None:
        agent = Agent([config()], transport=FakeTransport(), clock=Clock(0.0))

        agent.handle_packet(debug_packet("LEARN MODE=TRUE"), (HOST, 20910), now=1.0)
        self.assertTrue(agent.states["office"].learn_mode)

        agent.handle_packet(debug_packet("LEARN MODE=FALSE"), (HOST, 20910), now=1.0)
        self.assertFalse(agent.states["office"].learn_mode)

    def test_set_learn_mode_updates_state(self) -> None:
        agent = Agent([config()], transport=FakeTransport())

        self.assertTrue(agent.set_learn_mode("office", True))
        self.assertTrue(agent.states["office"].learn_mode)

        self.assertTrue(agent.set_learn_mode("office", False))
        self.assertFalse(agent.states["office"].learn_mode)

    def test_set_codec_updates_state(self) -> None:
        agent = Agent([config()], transport=FakeTransport())

        self.assertTrue(agent.set_codec("office", 60, sensor=2))

        state = agent.states["office"]
        self.assertEqual(state.configured_codec, 60)
        self.assertEqual(state.configured_sensor, 2)

    def test_offline_after_timeout(self) -> None:
        clock = Clock(0.0)
        agent = Agent([config()], transport=FakeTransport(), clock=clock)
        agent.handle_packet(status_packet(), (HOST, 20910), now=0.0)
        self.assertTrue(agent.states["office"].online)

        clock.now = 16.0
        agent.tick()

        self.assertFalse(agent.states["office"].online)

    def test_drain_dispatches_multiple_kits(self) -> None:
        transport = FakeTransport()
        agent = Agent(
            [
                config(name="office", host=HOST, mac=MAC),
                config(name="kitchen", host=HOST2, mac=MAC2),
            ],
            transport=transport,
            clock=Clock(0.0),
        )
        transport.queue.extend(
            [
                (status_packet(source_mac=MAC, mode=protocol.MODE_COOL), (HOST, 20910)),
                (enum_packet(source_mac=MAC2), (HOST2, 20910)),
                (ir_status_packet(source_mac=MAC), (HOST, 20910)),
            ]
        )

        agent.drain(now=1.0)

        self.assertEqual(agent.states["office"].status.mode, protocol.MODE_COOL)  # type: ignore[union-attr]
        self.assertEqual(agent.states["kitchen"].model, "HPA-4911")
        self.assertEqual(agent.states["office"].ir_status.rssi, 71)  # type: ignore[union-attr]


class AgentEnumerationTests(unittest.TestCase):
    def test_enumerate_sends_join_enumerate_all(self) -> None:
        transport = FakeTransport()
        agent = Agent([config()], transport=transport, clock=Clock(0.0))

        self.assertTrue(agent.enumerate("office"))

        request, address = transport.sent[-1]
        self.assertEqual(address, (HOST, 20910))
        self.assertEqual(request[7:13], MAC)
        self.assertEqual(request[16], protocol.CMD_JOIN)
        self.assertEqual(request[17], protocol.JOIN_ENUMERATE_ALL)

    def test_resync_sends_subscribe_enumerate_and_poll(self) -> None:
        transport = FakeTransport()
        agent = Agent([config()], transport=transport, clock=Clock(2.0))

        result = agent.resync("office")

        self.assertEqual(
            result,
            {"subscribe": True, "enumerate": True, "poll": True},
        )
        self.assertEqual(
            commands(transport),
            [
                (protocol.CMD_JOIN, protocol.JOIN_SUBSCRIBE),
                (protocol.CMD_JOIN, protocol.JOIN_ENUMERATE_ALL),
                (protocol.CMD_POLL, None),
            ],
        )
        state = agent.states["office"]
        self.assertEqual(state.last_subscribe, 2.0)
        self.assertEqual(state.last_poll, 2.0)

    def test_resync_reports_send_failures(self) -> None:
        transport = FakeTransport(fail_send=True)
        agent = Agent([config()], transport=transport, clock=Clock(0.0))

        result = agent.resync("office")

        self.assertEqual(
            result,
            {"subscribe": False, "enumerate": False, "poll": False},
        )
        self.assertEqual(agent.states["office"].failures, 3)
        self.assertIn("send failed", agent.states["office"].last_error or "")

    def test_log_sink_receives_debug_and_resolves_sender(self) -> None:
        transport = FakeTransport()
        agent = Agent(
            [config()],
            transport=transport,
            clock=Clock(2.0),
            wall_clock=Clock(123.0),
        )
        calls: list[tuple[object, ...]] = []
        agent.set_log_sink(
            lambda state, header, data, address, timestamp: calls.append(
                (state, header, data, address, timestamp)
            )
        )

        agent.handle_packet(
            debug_packet("BLE NAK [41]", source_mac=MAC),
            (HOST, 20911),
            now=2.0,
        )

        self.assertEqual(len(calls), 1)
        state, header, data, address, timestamp = calls[0]
        assert state is not None
        self.assertEqual(state.config.name, "office")
        self.assertEqual(header.source_mac, MAC)
        self.assertEqual(data[16], protocol.CMD_DEBUG)
        self.assertEqual(address, (HOST, 20911))
        self.assertEqual(timestamp, 123.0)

        calls.clear()
        agent.handle_packet(status_packet(), (HOST, 20911), now=2.0)
        self.assertEqual(calls, [])

        calls.clear()
        unknown = bytes.fromhex("aabbccddee99")
        agent.handle_packet(
            debug_packet("unknown mac", source_mac=unknown),
            (HOST, 20911),
            now=2.0,
        )
        self.assertEqual(calls[0][0].config.name, "office")

        calls.clear()
        agent.handle_packet(
            debug_packet("unknown sender", source_mac=unknown),
            ("10.0.0.9", 20911),
            now=2.0,
        )
        self.assertIsNone(calls[0][0])

    def test_enumerate_all_targets_every_kit(self) -> None:
        transport = FakeTransport()
        agent = Agent(
            [
                config(name="office", host=HOST, mac=MAC),
                config(name="kitchen", host=HOST2, mac=MAC2),
            ],
            transport=transport,
        )

        self.assertEqual(agent.enumerate_all(), 2)

        self.assertEqual(
            [address for _, address in transport.sent],
            [(HOST, 20910), (HOST2, 20910)],
        )

    def test_enumerate_unknown_kit_raises(self) -> None:
        agent = Agent([config()], transport=FakeTransport())

        with self.assertRaises(KeyError):
            agent.enumerate("missing")

    def test_query_ir_sends_custom_92(self) -> None:
        transport = FakeTransport()
        agent = Agent([config()], transport=transport)

        self.assertTrue(agent.query_ir("office"))

        request, address = transport.sent[-1]
        self.assertEqual(address, (HOST, 20910))
        self.assertEqual(request[16], protocol.CMD_CUSTOM)
        self.assertEqual(request[17], protocol.CUSTOM_IR_STATUS)
        self.assertEqual(request[18], 30)

    def test_query_ir_all_targets_every_kit(self) -> None:
        transport = FakeTransport()
        agent = Agent(
            [
                config(name="office", host=HOST, mac=MAC),
                config(name="kitchen", host=HOST2, mac=MAC2),
            ],
            transport=transport,
        )

        self.assertEqual(agent.query_ir_all(), 2)

        self.assertEqual(
            [address for _, address in transport.sent],
            [(HOST, 20910), (HOST2, 20910)],
        )


class AgentControlTests(unittest.TestCase):
    def make_agent(self) -> tuple[Agent, FakeTransport]:
        transport = FakeTransport()
        agent = Agent([config()], transport=transport, clock=Clock(0.0))
        agent.handle_packet(
            status_packet(
                mode=protocol.MODE_COOL,
                fan=protocol.FAN_MEDIUM,
                flags=0x10,
                target=24.0,
            ),
            (HOST, 20910),
            now=0.0,
        )
        return agent, transport

    def test_turn_on_and_off(self) -> None:
        agent, transport = self.make_agent()

        self.assertTrue(agent.turn_on("office"))
        self.assertEqual(transport.sent[-1][0][16], protocol.CMD_SET_MODE)
        self.assertEqual(transport.sent[-1][0][17:], bytes.fromhex("0102106009"))

        self.assertTrue(agent.turn_off("office"))
        self.assertEqual(transport.sent[-1][0][17:], bytes.fromhex("0002106009"))

    def test_set_temperature_fan_swing_turbo(self) -> None:
        agent, transport = self.make_agent()

        self.assertTrue(agent.set_temperature("office", 25.0))
        self.assertEqual(transport.sent[-1][0][17:], bytes.fromhex("010210c409"))

        self.assertTrue(agent.set_fan("office", protocol.FAN_HIGH))
        self.assertEqual(transport.sent[-1][0][17:], bytes.fromhex("010310c409"))

        self.assertTrue(agent.set_swing("office", horizontal=False))
        self.assertEqual(transport.sent[-1][0][17:], bytes.fromhex("010300c409"))

        self.assertTrue(agent.set_turbo("office", True))
        self.assertEqual(transport.sent[-1][0][17:], bytes.fromhex("010308c409"))

    def test_set_mode_uses_defaults_without_cached_status(self) -> None:
        transport = FakeTransport()
        agent = Agent([config()], transport=transport)

        self.assertTrue(agent.set_mode("office", protocol.MODE_COOL))

        packet = transport.sent[-1][0]
        self.assertEqual(packet[16], protocol.CMD_SET_MODE)
        self.assertEqual(
            packet[17:22],
            bytes(
                [
                    protocol.MODE_COOL,
                    protocol.FAN_LOW,
                    0,
                    0x60,
                    0x09,
                ]
            ),
        )

    def test_learning_helpers(self) -> None:
        agent, transport = self.make_agent()

        self.assertTrue(agent.set_learn_mode("office", True))
        self.assertEqual(transport.sent[-1][0][16:], bytes([protocol.CMD_CUSTOM, protocol.CUSTOM_LEARN_MODE, 1]))

        self.assertTrue(agent.set_codec("office", 50, 0))
        self.assertEqual(
            transport.sent[-1][0][16:],
            bytes([protocol.CMD_CUSTOM, protocol.CUSTOM_SET_CODEC, 50, 0]),
        )

        self.assertTrue(agent.calibrate_and_store("office"))
        self.assertEqual(transport.sent[-1][0][16:], bytes([protocol.CMD_CUSTOM, protocol.CUSTOM_CALIBRATE_STORE]))

        self.assertTrue(agent.beep("office"))
        self.assertEqual(transport.sent[-1][0][17:], bytes.fromhex("00ffff0080"))


class AgentCoverageTests(unittest.TestCase):
    def test_on_update_property(self) -> None:
        agent = Agent([config()], transport=FakeTransport())
        callback = lambda state: None

        self.assertIsNone(agent.on_update)
        agent.on_update = callback
        self.assertIs(agent.on_update, callback)

    def test_duplicate_mac_raises(self) -> None:
        with self.assertRaises(ValueError):
            Agent(
                [config(name="one"), config(name="two")],
                transport=FakeTransport(),
            )

    def test_short_packet_is_ignored(self) -> None:
        agent = Agent([config()], transport=FakeTransport())

        agent.handle_packet(b"\x00", (HOST, 20910), now=1.0)

        self.assertIsNone(agent.states["office"].status)

    def test_invalid_header_is_ignored(self) -> None:
        agent = Agent([config()], transport=FakeTransport())

        with patch(
            "intel_sensor_kit.agent.protocol.parse_header",
            side_effect=ValueError("bad header"),
        ):
            agent.handle_packet(bytes(17), (HOST, 20910), now=1.0)

        self.assertFalse(agent.states["office"].online)

    def test_ack_marks_online_and_second_ack_does_not_notify(self) -> None:
        updates = []
        agent = Agent(
            [config()],
            transport=FakeTransport(),
            on_update=updates.append,
        )
        ack = protocol.build_header(
            protocol.MAC_NONE,
            1,
            protocol.CMD_ACK,
            source_mac=MAC,
        )

        agent.handle_packet(ack, (HOST, 20910), now=1.0)
        self.assertTrue(agent.states["office"].online)
        self.assertEqual(len(updates), 1)

        agent.handle_packet(ack, (HOST, 20910), now=2.0)
        self.assertEqual(len(updates), 1)

    def test_forced_subscribe_and_poll(self) -> None:
        clock = Clock(5.0)
        transport = FakeTransport()
        agent = Agent([config()], transport=transport, clock=clock)

        self.assertTrue(agent.subscribe("office"))
        self.assertEqual(transport.sent[-1][0][17], protocol.JOIN_SUBSCRIBE)
        self.assertEqual(agent.states["office"].last_subscribe, 5.0)

        self.assertTrue(agent.poll("office"))
        self.assertEqual(transport.sent[-1][0][16], protocol.CMD_POLL)
        self.assertEqual(agent.states["office"].last_poll, 5.0)

    def test_set_mode_send_failure_does_not_update_state(self) -> None:
        transport = FakeTransport(fail_send=True)
        agent = Agent([config()], transport=transport)

        self.assertFalse(agent.set_mode("office", protocol.MODE_COOL))
        self.assertIsNone(agent.states["office"].status)
        self.assertFalse(agent.states["office"].online)

    def test_set_swing_vertical_only_and_no_change(self) -> None:
        transport = FakeTransport()
        agent = Agent([config()], transport=transport, clock=Clock(0.0))
        agent.handle_packet(
            status_packet(mode=protocol.MODE_COOL, fan=protocol.FAN_LOW, flags=0x00),
            (HOST, 20910),
            now=0.0,
        )

        self.assertTrue(agent.set_swing("office", vertical=True))
        self.assertEqual(transport.sent[-1][0][19], 0x20)

        self.assertTrue(agent.set_swing("office"))
        self.assertEqual(transport.sent[-1][0][19], 0x20)

    def test_sequence_source_is_used(self) -> None:
        sequences = iter([0x11, 0x12])
        transport = FakeTransport()
        agent = Agent(
            [config()],
            transport=transport,
            sequence_source=lambda: next(sequences),
        )

        agent.tick()

        self.assertEqual(transport.sent[0][0][13], 0x11)
        self.assertEqual(transport.sent[1][0][13], 0x12)


class AgentLifecycleTests(unittest.TestCase):
    def test_duplicate_name_raises(self) -> None:
        with self.assertRaises(ValueError):
            Agent([config(), config()], transport=FakeTransport())

    def test_close_closes_transport(self) -> None:
        transport = FakeTransport()
        agent = Agent([config()], transport=transport)

        agent.close()

        self.assertTrue(transport.closed)

    def test_get_state_unknown_name_raises(self) -> None:
        agent = Agent([config()], transport=FakeTransport())

        with self.assertRaises(KeyError):
            agent.get_state("missing")


if __name__ == "__main__":
    unittest.main()
