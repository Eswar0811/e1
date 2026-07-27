from __future__ import annotations

from pathlib import Path

from authentication.decision_logger import DecisionLogger
from authentication.statistics import AuthenticationStatistics


def _populate(path: Path) -> None:
    logger = DecisionLogger(path)
    logger.log(
        packet_number=1, device_id=1, predicted_node="node1", confidence=0.97, authentication_mode="normal",
        voltage_v=3.7, current_a=0.03, power_w=0.111, authentication_result="ACCEPT", latency_ms=475.2,
        capture_latency_ms=1.0, preprocessing_latency_ms=15.0, inference_latency_ms=450.0,
    )
    logger.log(
        packet_number=2, device_id=2, predicted_node="node2", confidence=0.5, authentication_mode="normal",
        voltage_v=3.6, current_a=0.03, power_w=0.108, authentication_result="REJECT", latency_ms=480.0,
        ground_truth_attack="forged_tag",
    )
    logger.log(
        packet_number=3, device_id=1, predicted_node="node1", confidence=0.99, authentication_mode="normal",
        voltage_v=3.7, current_a=0.03, power_w=0.11, authentication_result="ACCEPT", latency_ms=460.0,
        ground_truth_attack="replay",
    )
    logger.close()


def test_empty_csv_reports_zero(tmp_path: Path) -> None:
    stats = AuthenticationStatistics(tmp_path / "nonexistent.csv")
    summary = stats.summary()
    assert summary["total_packets"] == 0
    assert summary["accept_rate"] is None


def test_summary_over_populated_csv(tmp_path: Path) -> None:
    path = tmp_path / "decisions.csv"
    _populate(path)
    stats = AuthenticationStatistics(path)
    summary = stats.summary()
    assert summary["total_packets"] == 3
    assert summary["accepted"] == 2
    assert summary["rejected"] == 1
    assert summary["accept_rate"] == 2 / 3
    assert summary["avg_confidence"] is not None


def test_per_node_breakdown(tmp_path: Path) -> None:
    path = tmp_path / "decisions.csv"
    _populate(path)
    stats = AuthenticationStatistics(path)
    per_node = stats.per_node()
    node1 = per_node[per_node["device_id"] == 1].iloc[0]
    assert node1["packets"] == 2
    assert node1["accept_rate"] == 1.0


def test_detection_rates_without_ground_truth(tmp_path: Path) -> None:
    path = tmp_path / "decisions.csv"
    logger = DecisionLogger(path)
    logger.log(
        packet_number=1, device_id=1, predicted_node="node1", confidence=0.97, authentication_mode="normal",
        voltage_v=3.7, current_a=0.03, power_w=0.111, authentication_result="ACCEPT", latency_ms=100.0,
    )
    logger.close()
    rates = AuthenticationStatistics(path).detection_rates()
    assert not rates.has_ground_truth
    assert rates.false_accept_rate is None
    assert rates.false_reject_rate is None


def test_detection_rates_with_ground_truth(tmp_path: Path) -> None:
    path = tmp_path / "decisions.csv"
    _populate(path)
    rates = AuthenticationStatistics(path).detection_rates()
    assert rates.has_ground_truth
    # packet 2: attack, rejected -> correct. packet 3: attack, accepted -> false accept.
    assert rates.total_attacks == 2
    assert rates.total_legitimate == 1
    assert rates.false_accepts == 1
    assert rates.false_reject_rate == 0.0
    assert rates.false_accept_rate == 0.5
