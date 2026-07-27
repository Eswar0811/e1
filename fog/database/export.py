"""CSV / JSON export of the packet database."""

from __future__ import annotations

import csv
import json
import time
from pathlib import Path

from fog.database.repository import PacketRepository

_FIELDS = (
    "id",
    "node_id",
    "packet_type",
    "timestamp",
    "arrival_time",
    "sequence_number",
    "nonce",
    "crc",
    "packet_size",
    "packet_hash",
    "rssi",
    "snr",
    "energy",
    "latency_ms",
    "auth_result",
    "auth_reason",
    "ground_truth_attack",
    "created_at",
)


def export_csv(repo: PacketRepository, path: Path | None = None) -> Path:
    path = path or repo.export_dir / f"export_{int(time.time())}.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = repo.fetch_all()
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=_FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field) for field in _FIELDS})
    return path


def export_json(repo: PacketRepository, path: Path | None = None) -> Path:
    path = path or repo.export_dir / f"export_{int(time.time())}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = repo.fetch_all()
    with path.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row) + "\n")
    return path
