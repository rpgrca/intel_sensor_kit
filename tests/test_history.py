"""Unit tests for the SQLite history store."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from intel_sensor_kit import protocol
from intel_sensor_kit.history import HistoryStore

STATUS = protocol.Status(
    mode=protocol.MODE_COOL,
    fan=protocol.FAN_MEDIUM,
    flags=0x10,
    measured_temperature=24.3,
    target_temperature=24.0,
    timer_on_minutes=0,
    timer_off_minutes=0,
)


class HistoryStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.store = HistoryStore(":memory:")

    def tearDown(self) -> None:
        self.store.close()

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
        with self.assertRaises(ValueError):
            self.store.recent(limit=0)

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

    def test_close_is_idempotent(self) -> None:
        self.store.close()
        self.store.close()


if __name__ == "__main__":
    unittest.main()
