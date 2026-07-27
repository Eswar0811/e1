from __future__ import annotations

import csv
from pathlib import Path

from authentication.decision_logger import FIELDS, DecisionLogger


def _log_one(logger: DecisionLogger, packet_number: int = 1) -> None:
    logger.log(
        packet_number=packet_number,
        device_id=1,
        predicted_node="node1",
        confidence=0.97,
        authentication_mode="normal",
        voltage_v=3.7,
        current_a=0.03,
        power_w=0.111,
        authentication_result="ACCEPT",
        latency_ms=475.2,
        reason="ok",
    )


def test_writes_header_once(tmp_path: Path) -> None:
    path = tmp_path / "decisions.csv"
    with DecisionLogger(path) as logger:
        _log_one(logger, 1)
        _log_one(logger, 2)

    with path.open() as fh:
        rows = list(csv.reader(fh))
    assert rows[0] == list(FIELDS)
    assert len(rows) == 3  # header + 2 rows


def test_appends_across_reopen(tmp_path: Path) -> None:
    path = tmp_path / "decisions.csv"
    with DecisionLogger(path) as logger:
        _log_one(logger, 1)
    with DecisionLogger(path) as logger:
        _log_one(logger, 2)

    with path.open() as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 2
    assert [r["packet_number"] for r in rows] == ["1", "2"]


def test_optional_fields_default_to_empty_string(tmp_path: Path) -> None:
    path = tmp_path / "decisions.csv"
    with DecisionLogger(path) as logger:
        logger.log(
            packet_number=1,
            device_id=2,
            predicted_node=None,
            confidence=None,
            authentication_mode="low_energy",
            voltage_v=None,
            current_a=None,
            power_w=None,
            authentication_result="REJECT",
            latency_ms=10.0,
        )
    with path.open() as fh:
        rows = list(csv.DictReader(fh))
    row = rows[0]
    assert row["predicted_node"] == ""
    assert row["confidence"] == ""
    assert row["ground_truth_attack"] == ""


def test_creates_parent_directory(tmp_path: Path) -> None:
    path = tmp_path / "nested" / "dir" / "decisions.csv"
    with DecisionLogger(path) as logger:
        _log_one(logger)
    assert path.exists()
