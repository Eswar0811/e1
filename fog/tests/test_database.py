from __future__ import annotations

import csv
import json

from fog.database.export import export_csv, export_json
from fog.database.repository import PacketRecord, PacketRepository
from fog.protocol.enums import AuthResult
from fog.tests.conftest import make_signed_packet


def test_insert_and_fetch(database_config):
    repo = PacketRepository(database_config)
    repo.connect()
    packet = make_signed_packet()
    record = PacketRecord.from_packet(packet, AuthResult.AUTH_SUCCESS)
    row_id = repo.insert(record)

    assert row_id == 1
    assert repo.count() == 1

    rows = repo.fetch_recent(10)
    assert rows[0]["node_id"] == packet.node_id
    assert rows[0]["auth_result"] == "AUTH_SUCCESS"
    repo.close()


def test_fetch_all_preserves_insertion_order(database_config):
    repo = PacketRepository(database_config)
    repo.connect()
    for i in range(5):
        packet = make_signed_packet(sequence_number=i)
        repo.insert(PacketRecord.from_packet(packet, AuthResult.AUTH_SUCCESS))
    rows = repo.fetch_all()
    assert [r["sequence_number"] for r in rows] == [0, 1, 2, 3, 4]
    repo.close()


def test_export_csv(database_config, tmp_path):
    repo = PacketRepository(database_config)
    repo.connect()
    repo.insert(PacketRecord.from_packet(make_signed_packet(), AuthResult.AUTH_SUCCESS))
    path = export_csv(repo, tmp_path / "out.csv")
    rows = list(csv.DictReader(path.open()))
    assert len(rows) == 1
    repo.close()


def test_export_json(database_config, tmp_path):
    repo = PacketRepository(database_config)
    repo.connect()
    repo.insert(PacketRecord.from_packet(make_signed_packet(), AuthResult.AUTH_SUCCESS))
    path = export_json(repo, tmp_path / "out.jsonl")
    lines = path.read_text().splitlines()
    assert len(lines) == 1
    assert json.loads(lines[0])["auth_result"] == "AUTH_SUCCESS"
    repo.close()


def test_purge_older_than(database_config):
    repo = PacketRepository(database_config)
    repo.connect()
    record = PacketRecord.from_packet(make_signed_packet(), AuthResult.AUTH_SUCCESS)
    record.created_at = 0.0  # ancient
    repo.insert(record)
    removed = repo.purge_older_than(days=1)
    assert removed == 1
    assert repo.count() == 0
    repo.close()
