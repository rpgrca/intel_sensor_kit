"""SQLite-backed status history."""

from __future__ import annotations

import itertools
import sqlite3
import threading
from dataclasses import dataclass

from . import protocol


@dataclass(frozen=True)
class HistoryRecord:
    """One stored status snapshot."""

    timestamp: float
    kit: str
    online: bool
    mode: int
    fan: int
    flags: int
    measured_temperature: float
    target_temperature: float
    timer_on_minutes: int
    timer_off_minutes: int


@dataclass(frozen=True)
class HistorySummary:
    """Aggregated statistics for a time range."""

    start: float
    end: float
    count: int
    min_measured: float | None
    max_measured: float | None
    avg_measured: float | None
    min_target: float | None
    max_target: float | None
    avg_target: float | None
    on_seconds: float
    off_seconds: float
    mode_counts: dict[int, int]


class HistoryStore:
    """Thread-safe SQLite history store."""

    def __init__(self, path: str = ":memory:") -> None:
        self._lock = threading.Lock()
        self._closed = False
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp REAL NOT NULL,
                kit TEXT NOT NULL,
                online INTEGER NOT NULL,
                mode INTEGER NOT NULL,
                fan INTEGER NOT NULL,
                flags INTEGER NOT NULL,
                measured_temperature REAL NOT NULL,
                target_temperature REAL NOT NULL,
                timer_on_minutes INTEGER NOT NULL,
                timer_off_minutes INTEGER NOT NULL
            )
            """
        )
        self._conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_history_kit_ts "
            "ON history(kit, timestamp)"
        )
        self._conn.commit()

    def record(
        self,
        kit: str,
        status: protocol.Status,
        *,
        timestamp: float,
        online: bool = True,
    ) -> None:
        """Store one status snapshot."""
        with self._lock:
            self._ensure_open()
            self._conn.execute(
                """
                INSERT INTO history (
                    timestamp, kit, online, mode, fan, flags,
                    measured_temperature, target_temperature,
                    timer_on_minutes, timer_off_minutes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    timestamp,
                    kit,
                    int(online),
                    status.mode,
                    status.fan,
                    status.flags,
                    status.measured_temperature,
                    status.target_temperature,
                    status.timer_on_minutes,
                    status.timer_off_minutes,
                ),
            )
            self._conn.commit()

    def recent(self, kit: str | None = None, limit: int = 100) -> list[HistoryRecord]:
        """Return the newest records, optionally filtered by kit."""
        if limit < 1:
            raise ValueError("limit must be at least 1")

        query = (
            "SELECT timestamp, kit, online, mode, fan, flags, "
            "measured_temperature, target_temperature, "
            "timer_on_minutes, timer_off_minutes FROM history"
        )
        params: list[object] = []
        if kit is not None:
            query += " WHERE kit = ?"
            params.append(kit)
        query += " ORDER BY timestamp DESC, id DESC LIMIT ?"
        params.append(limit)

        with self._lock:
            self._ensure_open()
            rows = self._conn.execute(query, params).fetchall()

        return [self._row_to_record(row) for row in rows]

    def range(
        self,
        kit: str,
        from_ts: float,
        to_ts: float,
    ) -> list[HistoryRecord]:
        """Return records in a time range, oldest first."""
        with self._lock:
            self._ensure_open()
            rows = self._conn.execute(
                """
                SELECT timestamp, kit, online, mode, fan, flags,
                       measured_temperature, target_temperature,
                       timer_on_minutes, timer_off_minutes
                FROM history
                WHERE kit = ? AND timestamp >= ? AND timestamp <= ?
                ORDER BY timestamp ASC, id ASC
                """,
                (kit, from_ts, to_ts),
            ).fetchall()

        return [self._row_to_record(row) for row in rows]

    def summary(
        self,
        kit: str,
        from_ts: float,
        to_ts: float,
    ) -> HistorySummary:
        """Aggregate records in a time range."""
        rows = self.range(kit, from_ts, to_ts)
        if not rows:
            return HistorySummary(
                start=from_ts,
                end=to_ts,
                count=0,
                min_measured=None,
                max_measured=None,
                avg_measured=None,
                min_target=None,
                max_target=None,
                avg_target=None,
                on_seconds=0.0,
                off_seconds=0.0,
                mode_counts={},
            )

        measured = [row.measured_temperature for row in rows]
        target = [row.target_temperature for row in rows]
        on_seconds = 0.0
        off_seconds = 0.0
        for current, following in itertools.pairwise(rows):
            duration = max(0.0, following.timestamp - current.timestamp)
            if current.mode == protocol.MODE_OFF:
                off_seconds += duration
            else:
                on_seconds += duration

        mode_counts: dict[int, int] = {}
        for row in rows:
            mode_counts[row.mode] = mode_counts.get(row.mode, 0) + 1

        return HistorySummary(
            start=rows[0].timestamp,
            end=rows[-1].timestamp,
            count=len(rows),
            min_measured=min(measured),
            max_measured=max(measured),
            avg_measured=sum(measured) / len(measured),
            min_target=min(target),
            max_target=max(target),
            avg_target=sum(target) / len(target),
            on_seconds=on_seconds,
            off_seconds=off_seconds,
            mode_counts=mode_counts,
        )

    def close(self) -> None:
        """Close the database. Safe to call more than once."""
        with self._lock:
            if self._closed:
                return
            self._conn.close()
            self._closed = True

    def _ensure_open(self) -> None:
        if self._closed:
            raise RuntimeError("history store is closed")

    @staticmethod
    def _row_to_record(row: tuple[object, ...]) -> HistoryRecord:
        return HistoryRecord(
            timestamp=float(row[0]),  # type: ignore[arg-type]
            kit=str(row[1]),
            online=bool(row[2]),
            mode=int(row[3]),  # type: ignore[arg-type]
            fan=int(row[4]),  # type: ignore[arg-type]
            flags=int(row[5]),  # type: ignore[arg-type]
            measured_temperature=float(row[6]),  # type: ignore[arg-type]
            target_temperature=float(row[7]),  # type: ignore[arg-type]
            timer_on_minutes=int(row[8]),  # type: ignore[arg-type]
            timer_off_minutes=int(row[9]),  # type: ignore[arg-type]
        )
