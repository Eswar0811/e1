"""SQLite persistence for testbed scenario runs and per-packet channel/auth events.

Deliberately separate from :class:`fog.database.repository.PacketRepository`
(and its ``packets`` table): a testbed run's ground truth (channel drop
reason, duplicate/out-of-order flags, packet kind) has no equivalent in the
live hardware pipeline's schema, and keeping the two apart means neither
this module nor the existing, already-tested ``PacketRepository`` had to
change shape to accommodate the other.
"""

from __future__ import annotations

import json
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fog.config.schema import TestbedConfig
from fog.database.migrations import apply_migrations


@dataclass(slots=True)
class ScenarioRunRecord:
    """One row of the ``scenario_runs`` table."""

    run_id: str
    scenario: str
    node_count: int
    duration_s: float
    seed: int | None
    started_at: float
    config: dict[str, Any]


@dataclass(slots=True)
class TestbedEventRecord:
    """One row of the ``testbed_events`` table."""

    __test__ = False  # not a pytest test class despite the name prefix

    run_id: str
    node_id: int
    packet_kind: str
    sent_at: float
    delivered: bool
    packet_size: int
    arrival_at: float | None = None
    drop_reason: str | None = None
    corrupted: bool = False
    duplicate: bool = False
    out_of_order: bool = False
    delay_ms: float | None = None
    auth_result: str | None = None
    auth_reason: str | None = None
    ground_truth_attack: str | None = None
    energy: float | None = None
    latency_ms: float | None = None


class TestbedRepository:
    """Thin SQLite wrapper over ``scenario_runs`` and ``testbed_events``."""

    __test__ = False  # not a pytest test class despite the name prefix

    def __init__(self, config: TestbedConfig) -> None:
        self._config = config
        self._conn: sqlite3.Connection | None = None

    def connect(self) -> None:
        path = Path(self._config.db_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        # `db_path` is shared across every run (so `fog testbed runs` can
        # list history) and a single run can hold its write transaction
        # open across thousands of events, so a generous busy timeout plus
        # WAL (readers never block on a writer) matter here more than they
        # would for a single-process, single-writer table.
        self._conn = sqlite3.connect(str(path), timeout=30.0)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        apply_migrations(self._conn)

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def __enter__(self) -> TestbedRepository:
        self.connect()
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    @property
    def connection(self) -> sqlite3.Connection:
        if self._conn is None:
            raise RuntimeError("TestbedRepository.connect() has not been called")
        return self._conn

    def start_run(self, record: ScenarioRunRecord) -> None:
        self.connection.execute(
            """
            INSERT INTO scenario_runs (run_id, scenario, node_count, duration_s, seed, started_at, config_json)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record.run_id,
                record.scenario,
                record.node_count,
                record.duration_s,
                record.seed,
                record.started_at,
                json.dumps(record.config),
            ),
        )
        self.connection.commit()

    def finish_run(self, run_id: str, summary: dict[str, Any]) -> None:
        self.connection.execute(
            "UPDATE scenario_runs SET finished_at = ?, summary_json = ? WHERE run_id = ?",
            (time.time(), json.dumps(summary), run_id),
        )
        self.connection.commit()

    def insert_event(self, record: TestbedEventRecord) -> int:
        cursor = self.connection.execute(
            """
            INSERT INTO testbed_events (
                run_id, node_id, packet_kind, sent_at, arrival_at, delivered, drop_reason,
                corrupted, duplicate, out_of_order, delay_ms, packet_size,
                auth_result, auth_reason, ground_truth_attack, energy, latency_ms
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record.run_id,
                record.node_id,
                record.packet_kind,
                record.sent_at,
                record.arrival_at,
                int(record.delivered),
                record.drop_reason,
                int(record.corrupted),
                int(record.duplicate),
                int(record.out_of_order),
                record.delay_ms,
                record.packet_size,
                record.auth_result,
                record.auth_reason,
                record.ground_truth_attack,
                record.energy,
                record.latency_ms,
            ),
        )
        return int(cursor.lastrowid)

    def commit(self) -> None:
        self.connection.commit()

    def fetch_events(self, run_id: str) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            "SELECT * FROM testbed_events WHERE run_id = ? ORDER BY id ASC", (run_id,)
        ).fetchall()
        return [dict(row) for row in rows]

    def fetch_run(self, run_id: str) -> dict[str, Any] | None:
        row = self.connection.execute("SELECT * FROM scenario_runs WHERE run_id = ?", (run_id,)).fetchone()
        return dict(row) if row else None

    def fetch_runs(self, limit: int = 50) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            "SELECT * FROM scenario_runs ORDER BY started_at DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(row) for row in rows]
