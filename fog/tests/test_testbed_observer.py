"""Tests for fog.testbed.observer (the Observer pattern implementation)."""

from __future__ import annotations

import json
from pathlib import Path

from fog.testbed.observer import (
    EventBus,
    JsonSnapshotObserver,
    LoggingObserver,
    SimulationEvent,
    StatsObserver,
)


def test_event_bus_publishes_to_every_subscriber():
    bus = EventBus()
    received_a, received_b = [], []

    class Collector:
        def __init__(self, sink):
            self._sink = sink

        def notify(self, event):
            self._sink.append(event)

    bus.subscribe(Collector(received_a))
    bus.subscribe(Collector(received_b))
    event = SimulationEvent(kind="packet_sent", at=1.0, payload={"node_id": 1})
    bus.publish(event)

    assert received_a == [event]
    assert received_b == [event]


def test_event_bus_unsubscribe_stops_delivery():
    bus = EventBus()
    received = []

    class Collector:
        def notify(self, event):
            received.append(event)

    observer = Collector()
    bus.subscribe(observer)
    bus.publish(SimulationEvent(kind="tick", at=0.0))
    bus.unsubscribe(observer)
    bus.publish(SimulationEvent(kind="tick", at=1.0))

    assert len(received) == 1


def test_stats_observer_counts_by_kind():
    stats = StatsObserver()
    stats.notify(SimulationEvent(kind="packet_sent", at=0.0))
    stats.notify(SimulationEvent(kind="packet_dropped", at=0.1))
    stats.notify(SimulationEvent(kind="packet_delivered", at=0.2, payload={"duplicate": True}))
    stats.notify(SimulationEvent(kind="packet_delivered", at=0.3, payload={"corrupted": True}))
    stats.notify(SimulationEvent(kind="auth_outcome", at=0.4, payload={"auth_result": "AUTH_SUCCESS"}))
    stats.notify(SimulationEvent(kind="auth_outcome", at=0.5, payload={"auth_result": "AUTH_REPLAY"}))

    snapshot = stats.snapshot()
    assert snapshot["sent"] == 1
    assert snapshot["dropped"] == 1
    assert snapshot["delivered"] == 2
    assert snapshot["duplicates"] == 1
    assert snapshot["channel_corrupted"] == 1
    assert snapshot["auth_success"] == 1
    assert snapshot["auth_fail"] == 1
    assert snapshot["replay_detected"] == 1


def test_logging_observer_does_not_raise_on_any_event_kind():
    observer = LoggingObserver()
    for kind in (
        "packet_sent",
        "packet_dropped",
        "node_reboot",
        "auth_outcome",
        "scenario_start",
        "scenario_end",
        "unknown_kind",
    ):
        observer.notify(
            SimulationEvent(kind=kind, at=0.0, payload={"auth_result": "AUTH_FAIL", "node_id": 1, "reason": "x"})
        )


def test_json_snapshot_observer_writes_file_on_boundaries(tmp_path: Path):
    stats = StatsObserver()
    path = tmp_path / "live_status.json"
    observer = JsonSnapshotObserver(path, stats, run_id="r1", scenario="normal_operation", every_n=1000)

    observer.notify(SimulationEvent(kind="scenario_start", at=0.0))
    assert path.exists()
    data = json.loads(path.read_text())
    assert data["run_id"] == "r1"
    assert data["scenario"] == "normal_operation"
    assert data["status"] == "running"

    observer.notify(SimulationEvent(kind="scenario_end", at=10.0))
    data = json.loads(path.read_text())
    assert data["status"] == "finished"


def test_json_snapshot_observer_respects_every_n(tmp_path: Path):
    stats = StatsObserver()
    path = tmp_path / "live_status.json"
    observer = JsonSnapshotObserver(path, stats, run_id="r1", scenario="s", every_n=10)

    for _ in range(9):
        observer.notify(SimulationEvent(kind="packet_sent", at=0.0))
    assert not path.exists()

    observer.notify(SimulationEvent(kind="packet_sent", at=0.0))
    assert path.exists()
