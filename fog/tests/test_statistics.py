from __future__ import annotations

from fog.analytics.statistics import StatisticsEngine
from fog.database.repository import PacketRecord, PacketRepository
from fog.protocol.enums import AuthResult
from fog.tests.conftest import make_signed_packet


def _insert(repo, auth_result, ground_truth_attack=None, node_id=1):
    packet = make_signed_packet(node_id=node_id)
    record = PacketRecord.from_packet(packet, auth_result, ground_truth_attack=ground_truth_attack)
    repo.insert(record)


def test_summary_empty_db(database_config):
    repo = PacketRepository(database_config)
    repo.connect()
    stats = StatisticsEngine(repo)
    assert stats.summary() == {"total_packets": 0}
    repo.close()


def test_summary_and_per_node(database_config):
    repo = PacketRepository(database_config)
    repo.connect()
    _insert(repo, AuthResult.AUTH_SUCCESS, node_id=1)
    _insert(repo, AuthResult.AUTH_SUCCESS, node_id=1)
    _insert(repo, AuthResult.AUTH_FAIL, node_id=2)

    stats = StatisticsEngine(repo)
    summary = stats.summary()
    assert summary["total_packets"] == 3
    assert summary["unique_nodes"] == 2
    assert abs(summary["success_rate"] - 2 / 3) < 1e-9

    per_node = stats.per_node()
    assert set(per_node["node_id"]) == {1, 2}
    repo.close()


def test_detection_metrics(database_config):
    repo = PacketRepository(database_config)
    repo.connect()
    _insert(repo, AuthResult.AUTH_SUCCESS, ground_truth_attack=None)  # true negative
    _insert(repo, AuthResult.AUTH_REPLAY, ground_truth_attack="replay")  # true positive
    _insert(repo, AuthResult.AUTH_SUCCESS, ground_truth_attack="replay")  # false negative (missed attack)
    _insert(repo, AuthResult.AUTH_FAIL, ground_truth_attack=None)  # false positive

    stats = StatisticsEngine(repo)
    metrics = stats.detection_metrics()
    assert metrics.true_positives == 1
    assert metrics.false_negatives == 1
    assert metrics.true_negatives == 1
    assert metrics.false_positives == 1
    assert 0.0 < metrics.precision < 1.0
    assert 0.0 < metrics.recall < 1.0
    repo.close()
