"""Unit tests for the SQLite history store."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from intel_sensor_kit import protocol
from intel_sensor_kit.history import HistoryStore, HistorySummary

STATUS = protocol.Status(
    mode=protocol.MODE_COOL,
    fan=protocol.FAN_MEDIUM,
    flags=0x10,
    measured_temperature=24.3,
    target_temperature=24.0,
    timer_on_minutes=0,
    timer_off_minutes=0,
)


def status(mode: int, measured: float, target: float) -> protocol.Status:
    return protocol.Status(
        mode=mode,
        fan=protocol.FAN_LOW,
        flags=0,
        measured_temperature=measured,
        target_temperature=target,
        timer_on_minutes=0,
        timer_off_minutes=0,
    )


class HistoryStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.store = HistoryStore(":memory:")

    def tearDown(self) -> None:
        self.store.close()

    def test_default_path_uses_in_memory_database(self) -> None:
        with patch("intel_sensor_kit.history.sqlite3.connect") as connect:
            HistoryStore()

        connect.assert_called_once_with(":memory:", check_same_thread=False)

    def test_record_and_recent(self) -> None:
        self.store.record("office", STATUS, timestamp=1.0, online=True)

        rows = self.store.recent("office")

        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row.kit, "office")
        self.assertEqual(row.timestamp, 1.0)
        self.assertTrue(row.online)
        self.assertEqual(row.mode, protocol.MODE_COOL)
        self.assertEqual(row.fan, protocol.FAN_MEDIUM)
        self.assertEqual(row.flags, 0x10)
        self.assertAlmostEqual(row.measured_temperature, 24.3)
        self.assertAlmostEqual(row.target_temperature, 24.0)
        self.assertEqual(row.timer_on_minutes, 0)
        self.assertEqual(row.timer_off_minutes, 0)

    def test_recent_is_newest_first_and_limited(self) -> None:
        for index in range(3):
            self.store.record("office", STATUS, timestamp=float(index), online=True)

        rows = self.store.recent("office", limit=2)

        self.assertEqual([row.timestamp for row in rows], [2.0, 1.0])

    def test_recent_filters_by_kit(self) -> None:
        self.store.record("office", STATUS, timestamp=1.0, online=True)
        self.store.record("kitchen", STATUS, timestamp=2.0, online=False)

        office = self.store.recent("office")
        all_rows = self.store.recent()

        self.assertEqual([row.kit for row in office], ["office"])
        self.assertEqual([row.kit for row in all_rows], ["kitchen", "office"])
        self.assertFalse(all_rows[0].online)

    def test_recent_rejects_non_positive_limit(self) -> None:
        with self.assertRaisesRegex(ValueError, r"^limit must be at least 1$"):
            self.store.recent(limit=0)

    def test_recent_default_limit_is_100(self) -> None:
        for index in range(101):
            self.store.record(
                "office",
                STATUS,
                timestamp=float(index),
                online=True,
            )

        rows = self.store.recent()

        self.assertEqual(len(rows), 100)
        self.assertEqual(rows[0].timestamp, 100.0)
        self.assertEqual(rows[-1].timestamp, 1.0)

    def test_recent_accepts_limit_one(self) -> None:
        self.store.record("office", STATUS, timestamp=1.0)
        self.store.record("office", STATUS, timestamp=2.0)

        rows = self.store.recent("office", limit=1)

        self.assertEqual([row.timestamp for row in rows], [2.0])

    def test_range_filters_and_orders(self) -> None:
        self.store.record("office", STATUS, timestamp=1.0)
        self.store.record("kitchen", STATUS, timestamp=2.0)
        self.store.record("office", STATUS, timestamp=3.0)

        rows = self.store.range("office", 1.0, 3.0)

        self.assertEqual([row.timestamp for row in rows], [1.0, 3.0])

    def test_summary(self) -> None:
        self.store.record("office", status(protocol.MODE_COOL, 20.0, 22.0), timestamp=0.0)
        self.store.record("office", status(protocol.MODE_OFF, 21.0, 22.0), timestamp=10.0)
        self.store.record("office", status(protocol.MODE_COOL, 22.0, 23.0), timestamp=20.0)
        self.store.record("office", status(protocol.MODE_OFF, 23.0, 23.0), timestamp=30.0)

        summary = self.store.summary("office", 0.0, 30.0)

        self.assertIsInstance(summary, HistorySummary)
        self.assertEqual(summary.count, 4)
        self.assertEqual(summary.start, 0.0)
        self.assertEqual(summary.end, 30.0)
        self.assertAlmostEqual(summary.min_measured, 20.0)
        self.assertAlmostEqual(summary.max_measured, 23.0)
        self.assertAlmostEqual(summary.avg_measured, 21.5)
        self.assertAlmostEqual(summary.min_target, 22.0)
        self.assertAlmostEqual(summary.max_target, 23.0)
        self.assertAlmostEqual(summary.avg_target, 22.5)
        self.assertAlmostEqual(summary.on_seconds, 20.0)
        self.assertAlmostEqual(summary.off_seconds, 10.0)
        self.assertEqual(summary.mode_counts[protocol.MODE_COOL], 2)
        self.assertEqual(summary.mode_counts[protocol.MODE_OFF], 2)

    def test_empty_summary(self) -> None:
        summary = self.store.summary("office", 0.0, 30.0)

        self.assertEqual(summary.count, 0)
        self.assertEqual(summary.start, 0.0)
        self.assertEqual(summary.end, 30.0)
        self.assertIsNone(summary.min_measured)
        self.assertIsNone(summary.max_measured)
        self.assertIsNone(summary.avg_measured)
        self.assertEqual(summary.on_seconds, 0.0)
        self.assertEqual(summary.off_seconds, 0.0)
        self.assertEqual(summary.mode_counts, {})

    def test_persists_to_file(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history.sqlite3"
            first = HistoryStore(str(path))
            first.record("office", STATUS, timestamp=1.0, online=True)
            first.close()

            second = HistoryStore(str(path))
            try:
                rows = second.recent("office")
                self.assertEqual(len(rows), 1)
                self.assertEqual(rows[0].kit, "office")
            finally:
                second.close()

    def test_add_and_recent_logs(self) -> None:
        log_id = self.store.add_log(
            timestamp=2.0,
            kit="office",
            source_ip="192.168.1.50",
            source_mac="aa:bb:cc:dd:ee:ff",
            command=protocol.CMD_DEBUG,
            subcommand=66,
            kind="debug",
            text="BLE NAK [41]",
            raw_hex="f5",
        )
        self.assertGreater(log_id, 0)
        self.store.add_log(
            timestamp=1.0,
            kit=None,
            source_ip="192.168.1.51",
            source_mac="aa:bb:cc:dd:ee:01",
            command=protocol.CMD_JOIN,
            subcommand=protocol.JOIN_KEY_REQUEST,
            kind="key_request",
            text=None,
            raw_hex="a1",
        )

        office = self.store.recent_logs("office")

        self.assertEqual(len(office), 1)
        row = office[0]
        self.assertEqual(row.kit, "office")
        self.assertEqual(row.source_ip, "192.168.1.50")
        self.assertEqual(row.source_mac, "aa:bb:cc:dd:ee:ff")
        self.assertEqual(row.command, protocol.CMD_DEBUG)
        self.assertEqual(row.subcommand, 66)
        self.assertEqual(row.kind, "debug")
        self.assertEqual(row.text, "BLE NAK [41]")
        self.assertEqual(row.raw_hex, "f5")
        self.assertEqual(row.timestamp, 2.0)

        all_rows = self.store.recent_logs()
        self.assertEqual([row.kit for row in all_rows], ["office", None])
        key_rows = self.store.recent_logs(kind="key_request")
        self.assertEqual(len(key_rows), 1)
        self.assertIsNone(key_rows[0].text)
        self.assertEqual(len(self.store.recent_logs(limit=1)), 1)

    def test_add_log_returns_id_and_preserves_none_subcommand(self) -> None:
        log_id = self.store.add_log(
            timestamp=3.0,
            kit="office",
            source_ip="192.168.1.50",
            source_mac="aa:bb:cc:dd:ee:ff",
            command=protocol.CMD_TIME_SYNC,
            subcommand=None,
            kind="time_sync",
            text=None,
            raw_hex="fb",
        )

        rows = self.store.recent_logs("office")

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].id, log_id)
        self.assertIsNone(rows[0].subcommand)
        self.assertEqual(rows[0].kind, "time_sync")

    def test_recent_logs_default_limit_is_200(self) -> None:
        for index in range(201):
            self.store.add_log(
                timestamp=float(index),
                kit="office",
                source_ip="192.168.1.50",
                source_mac="aa:bb:cc:dd:ee:ff",
                command=protocol.CMD_DEBUG,
                subcommand=66,
                kind="debug",
                text=f"log {index}",
                raw_hex="f5",
            )

        rows = self.store.recent_logs()

        self.assertEqual(len(rows), 200)
        self.assertEqual(rows[0].text, "log 200")
        self.assertEqual(rows[-1].text, "log 1")

    def test_recent_logs_filters_by_kit_and_kind(self) -> None:
        self.store.add_log(
            timestamp=1.0,
            kit="office",
            source_ip="192.168.1.50",
            source_mac="aa:bb:cc:dd:ee:ff",
            command=protocol.CMD_DEBUG,
            subcommand=66,
            kind="debug",
            text="office debug",
            raw_hex="f5",
        )
        self.store.add_log(
            timestamp=2.0,
            kit="office",
            source_ip="192.168.1.50",
            source_mac="aa:bb:cc:dd:ee:ff",
            command=protocol.CMD_JOIN,
            subcommand=protocol.JOIN_KEY_REQUEST,
            kind="key_request",
            text=None,
            raw_hex="a1",
        )
        self.store.add_log(
            timestamp=3.0,
            kit="kitchen",
            source_ip="192.168.1.51",
            source_mac="aa:bb:cc:dd:ee:01",
            command=protocol.CMD_DEBUG,
            subcommand=66,
            kind="debug",
            text="kitchen debug",
            raw_hex="f5",
        )

        rows = self.store.recent_logs(kit="office", kind="debug")

        self.assertEqual([row.text for row in rows], ["office debug"])

    def test_recent_logs_rejects_non_positive_limit(self) -> None:
        with self.assertRaisesRegex(ValueError, r"^limit must be at least 1$"):
            self.store.recent_logs(limit=0)

    def test_logs_persist_to_file(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history.sqlite3"
            first = HistoryStore(str(path))
            first.add_log(
                timestamp=1.0,
                kit="office",
                source_ip="192.168.1.50",
                source_mac="aa:bb:cc:dd:ee:ff",
                command=protocol.CMD_DEBUG,
                subcommand=66,
                kind="debug",
                text="BLE NAK [41]",
                raw_hex="f5",
            )
            first.close()

            second = HistoryStore(str(path))
            try:
                rows = second.recent_logs("office")
                self.assertEqual(len(rows), 1)
                self.assertEqual(rows[0].text, "BLE NAK [41]")
            finally:
                second.close()

    def test_record_online_default_and_distinct_timers(self) -> None:
        self.store.record(
            "office",
            protocol.Status(
                mode=protocol.MODE_COOL,
                fan=protocol.FAN_LOW,
                flags=0,
                measured_temperature=20.0,
                target_temperature=22.0,
                timer_on_minutes=15,
                timer_off_minutes=30,
            ),
            timestamp=1.0,
        )

        row = self.store.recent("office")[0]

        self.assertTrue(row.online)
        self.assertEqual(row.timer_on_minutes, 15)
        self.assertEqual(row.timer_off_minutes, 30)

    def test_summary_short_intervals_and_multiple_off_periods(self) -> None:
        self.store.record(
            "office",
            status(protocol.MODE_OFF, 20.0, 22.0),
            timestamp=0.0,
        )
        self.store.record(
            "office",
            status(protocol.MODE_COOL, 20.0, 22.0),
            timestamp=0.5,
        )
        self.store.record(
            "office",
            status(protocol.MODE_OFF, 20.0, 22.0),
            timestamp=1.0,
        )
        self.store.record(
            "office",
            status(protocol.MODE_OFF, 20.0, 22.0),
            timestamp=1.5,
        )

        summary = self.store.summary("office", 0.0, 2.0)

        self.assertAlmostEqual(summary.on_seconds, 0.5)
        self.assertAlmostEqual(summary.off_seconds, 1.0)

    def test_methods_after_close_raise(self) -> None:
        self.store.close()

        with self.assertRaisesRegex(RuntimeError, r"^history store is closed$"):
            self.store.recent()

    def test_close_is_idempotent(self) -> None:
        self.store.close()
        self.store.close()


if __name__ == "__main__":
    unittest.main()
