"""Tests for fog.database.testbed_repository.TestbedRepository."""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from fog.config.schema import TestbedConfig
from fog.database.testbed_repository import ScenarioRunRecord, TestbedEventRecord, TestbedRepository


def _repo(tmp_path: Path) -> TestbedRepository:
    return TestbedRepository(TestbedConfig(db_path=tmp_path / "testbed.db"))


def test_connect_creates_db_file(tmp_path: Path):
    repo = _repo(tmp_path)
    repo.connect()
    assert (tmp_path / "testbed.db").exists()
    repo.close()


def test_start_run_and_fetch_run_roundtrip(tmp_path: Path):
    repo = _repo(tmp_path)
    repo.connect()
    repo.start_run(
        ScenarioRunRecord(
            run_id="r1",
            scenario="normal_operation",
            node_count=3,
            duration_s=10.0,
            seed=1,
            started_at=time.time(),
            config={"a": 1},
        )
    )
    row = repo.fetch_run("r1")
    assert row is not None
    assert row["scenario"] == "normal_operation"
    assert row["node_count"] == 3
    assert row["finished_at"] is None
    repo.close()


def test_finish_run_sets_summary_and_finished_at(tmp_path: Path):
    repo = _repo(tmp_path)
    repo.connect()
    repo.start_run(
        ScenarioRunRecord(
            run_id="r1", scenario="s", node_count=1, duration_s=1.0, seed=None, started_at=time.time(), config={}
        )
    )
    repo.finish_run("r1", {"packet_delivery_ratio": 0.9})
    row = repo.fetch_run("r1")
    assert row["finished_at"] is not None
    assert '"packet_delivery_ratio": 0.9' in row["summary_json"]
    repo.close()


def test_insert_and_fetch_events(tmp_path: Path):
    repo = _repo(tmp_path)
    repo.connect()
    repo.start_run(
        ScenarioRunRecord(
            run_id="r1", scenario="s", node_count=1, duration_s=1.0, seed=None, started_at=time.time(), config={}
        )
    )
    for i in range(3):
        repo.insert_event(
            TestbedEventRecord(
                run_id="r1",
                node_id=1,
                packet_kind="normal",
                sent_at=float(i),
                delivered=True,
                packet_size=64,
                auth_result="AUTH_SUCCESS",
            )
        )
    repo.commit()
    events = repo.fetch_events("r1")
    assert len(events) == 3
    assert all(e["run_id"] == "r1" for e in events)
    assert [e["sent_at"] for e in events] == [0.0, 1.0, 2.0]
    repo.close()


def test_fetch_runs_orders_newest_first(tmp_path: Path):
    repo = _repo(tmp_path)
    repo.connect()
    for i, run_id in enumerate(("r1", "r2", "r3")):
        repo.start_run(
            ScenarioRunRecord(
                run_id=run_id,
                scenario="s",
                node_count=1,
                duration_s=1.0,
                seed=None,
                started_at=time.time() + i,
                config={},
            )
        )
    runs = repo.fetch_runs(limit=10)
    assert [r["run_id"] for r in runs] == ["r3", "r2", "r1"]
    repo.close()


def test_two_repositories_can_both_write_without_locking(tmp_path: Path):
    """WAL mode (see connect()) should let a second connection write without a fight."""
    repo_a = _repo(tmp_path)
    repo_a.connect()
    repo_a.start_run(
        ScenarioRunRecord(
            run_id="a", scenario="s", node_count=1, duration_s=1.0, seed=None, started_at=time.time(), config={}
        )
    )

    repo_b = TestbedRepository(TestbedConfig(db_path=tmp_path / "testbed.db"))
    repo_b.connect()
    repo_b.start_run(
        ScenarioRunRecord(
            run_id="b", scenario="s", node_count=1, duration_s=1.0, seed=None, started_at=time.time(), config={}
        )
    )
    repo_b.close()
    repo_a.close()


def test_connection_property_raises_before_connect(tmp_path: Path):
    repo = _repo(tmp_path)
    with pytest.raises(RuntimeError, match="connect"):
        _ = repo.connection


def test_context_manager_connects_and_closes(tmp_path: Path):
    with _repo(tmp_path) as repo:
        repo.start_run(
            ScenarioRunRecord(
                run_id="r1", scenario="s", node_count=1, duration_s=1.0, seed=None, started_at=time.time(), config={}
            )
        )
        assert repo.fetch_run("r1") is not None
    with pytest.raises(RuntimeError):
        _ = repo.connection
