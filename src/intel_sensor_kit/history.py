"""SQLite-backed status history and cloud telemetry logs."""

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


@dataclass(frozen=True)
class CloudLogRecord:
    """One persisted cloud/telemetry packet."""

    id: int
    timestamp: float
    kit: str | None
    source_ip: str
    source_mac: str
    command: int
    subcommand: int | None
    kind: str
    text: str | None
    raw_hex: str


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
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS cloud_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp REAL NOT NULL,
                kit TEXT,
                source_ip TEXT NOT NULL,
                source_mac TEXT NOT NULL,
                command INTEGER NOT NULL,
                subcommand INTEGER,
                kind TEXT NOT NULL,
                text TEXT,
                raw_hex TEXT NOT NULL
            )
            """
        )
        self._conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_cloud_logs_kit_ts "
            "ON cloud_logs(kit, timestamp)"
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

    def add_log(
        self,
        *,
        timestamp: float,
        kit: str | None,
        source_ip: str,
        source_mac: str,
        command: int,
        subcommand: int | None,
        kind: str,
        text: str | None,
        raw_hex: str,
    ) -> int:
        """Persist one cloud/telemetry packet."""
        with self._lock:
            self._ensure_open()
            cursor = self._conn.execute(
                """
                INSERT INTO cloud_logs (
                    timestamp, kit, source_ip, source_mac, command,
                    subcommand, kind, text, raw_hex
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    timestamp,
                    kit,
                    source_ip,
                    source_mac,
                    command,
                    subcommand,
                    kind,
                    text,
                    raw_hex,
                ),
            )
            self._conn.commit()
            return int(cursor.lastrowid or 0)

    def recent_logs(
        self,
        kit: str | None = None,
        limit: int = 200,
        kind: str | None = None,
    ) -> list[CloudLogRecord]:
        """Return newest cloud logs, optionally filtered by kit/kind."""
        if limit < 1:
            raise ValueError("limit must be at least 1")

        query = (
            "SELECT id, timestamp, kit, source_ip, source_mac, command, "
            "subcommand, kind, text, raw_hex FROM cloud_logs"
        )
        clauses: list[str] = []
        params: list[object] = []
        if kit is not None:
            clauses.append("kit = ?")
            params.append(kit)
        if kind is not None:
            clauses.append("kind = ?")
            params.append(kind)
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        query += " ORDER BY timestamp DESC, id DESC LIMIT ?"
        params.append(limit)

        with self._lock:
            self._ensure_open()
            rows = self._conn.execute(query, params).fetchall()

        return [self._row_to_log(row) for row in rows]

    @staticmethod
    def _row_to_log(row: tuple[object, ...]) -> CloudLogRecord:
        return CloudLogRecord(
            id=int(row[0]),  # type: ignore[arg-type]
            timestamp=float(row[1]),  # type: ignore[arg-type]
            kit=str(row[2]) if row[2] is not None else None,
            source_ip=str(row[3]),
            source_mac=str(row[4]),
            command=int(row[5]),  # type: ignore[arg-type]
            subcommand=int(row[6]) if row[6] is not None else None,
            kind=str(row[7]),
            text=str(row[8]) if row[8] is not None else None,
            raw_hex=str(row[9]),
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
