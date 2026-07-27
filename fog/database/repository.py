"""SQLite persistence for processed packets."""

from __future__ import annotations

import hashlib
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fog.config.schema import DatabaseConfig
from fog.protocol.enums import AuthResult
from fog.protocol.packet import Packet

_SCHEMA = """
CREATE TABLE IF NOT EXISTS packets (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    node_id             INTEGER NOT NULL,
    packet_type         TEXT    NOT NULL,
    timestamp           INTEGER NOT NULL,
    arrival_time        REAL    NOT NULL,
    sequence_number     INTEGER NOT NULL,
    nonce               TEXT    NOT NULL,
    crc                 INTEGER NOT NULL,
    packet_size         INTEGER NOT NULL,
    packet_hash         TEXT    NOT NULL,
    rssi                REAL,
    snr                 REAL,
    energy              REAL,
    latency_ms          REAL,
    auth_result         TEXT    NOT NULL,
    auth_reason         TEXT,
    ground_truth_attack TEXT,
    created_at          REAL    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_packets_node_id ON packets(node_id);
CREATE INDEX IF NOT EXISTS idx_packets_created_at ON packets(created_at);
CREATE INDEX IF NOT EXISTS idx_packets_auth_result ON packets(auth_result);
"""


@dataclass(slots=True)
class PacketRecord:
    """One row of the ``packets`` table."""

    node_id: int
    packet_type: str
    timestamp: int
    arrival_time: float
    sequence_number: int
    nonce: str
    crc: int
    packet_size: int
    packet_hash: str
    auth_result: str
    rssi: float | None = None
    snr: float | None = None
    energy: float | None = None
    latency_ms: float | None = None
    auth_reason: str = ""
    ground_truth_attack: str | None = None
    created_at: float = 0.0
    id: int | None = None

    @classmethod
    def from_packet(
        cls,
        packet: Packet,
        auth_result: AuthResult,
        auth_reason: str = "",
        ground_truth_attack: str | None = None,
    ) -> PacketRecord:
        raw = packet.serialize()
        return cls(
            node_id=packet.node_id,
            packet_type=packet.packet_type.name,
            timestamp=packet.timestamp,
            arrival_time=packet.metadata.arrival_time,
            sequence_number=packet.sequence_number,
            nonce=packet.nonce.hex(),
            crc=packet.crc,
            packet_size=len(raw),
            packet_hash=hashlib.sha256(raw).hexdigest(),
            auth_result=auth_result.name,
            auth_reason=auth_reason,
            rssi=packet.rssi,
            snr=packet.snr,
            energy=packet.metadata.energy,
            latency_ms=packet.metadata.latency_ms,
            ground_truth_attack=ground_truth_attack or packet.metadata.ground_truth_attack,
            created_at=time.time(),
        )


class PacketRepository:
    """Thin, dependency-free wrapper over a SQLite ``packets`` table."""

    def __init__(self, config: DatabaseConfig) -> None:
        self._config = config
        self._conn: sqlite3.Connection | None = None

    def connect(self) -> None:
        path = Path(self._config.path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(path))
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(_SCHEMA)
        self._conn.commit()

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def __enter__(self) -> PacketRepository:
        self.connect()
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    @property
    def export_dir(self) -> Path:
        return Path(self._config.export_dir)

    @property
    def connection(self) -> sqlite3.Connection:
        if self._conn is None:
            raise RuntimeError("PacketRepository.connect() has not been called")
        return self._conn

    def insert(self, record: PacketRecord) -> int:
        cursor = self.connection.execute(
            """
            INSERT INTO packets (
                node_id, packet_type, timestamp, arrival_time, sequence_number, nonce,
                crc, packet_size, packet_hash, rssi, snr, energy, latency_ms,
                auth_result, auth_reason, ground_truth_attack, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record.node_id,
                record.packet_type,
                record.timestamp,
                record.arrival_time,
                record.sequence_number,
                record.nonce,
                record.crc,
                record.packet_size,
                record.packet_hash,
                record.rssi,
                record.snr,
                record.energy,
                record.latency_ms,
                record.auth_result,
                record.auth_reason,
                record.ground_truth_attack,
                record.created_at,
            ),
        )
        self.connection.commit()
        return int(cursor.lastrowid)

    def count(self) -> int:
        row = self.connection.execute("SELECT COUNT(*) AS c FROM packets").fetchone()
        return int(row["c"])

    def fetch_recent(self, limit: int = 100) -> list[dict[str, Any]]:
        rows = self.connection.execute("SELECT * FROM packets ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(row) for row in rows]

    def fetch_all(self) -> list[dict[str, Any]]:
        rows = self.connection.execute("SELECT * FROM packets ORDER BY id ASC").fetchall()
        return [dict(row) for row in rows]

    def purge_older_than(self, days: int) -> int:
        cutoff = time.time() - days * 86400
        cursor = self.connection.execute("DELETE FROM packets WHERE created_at < ?", (cutoff,))
        self.connection.commit()
        return cursor.rowcount
