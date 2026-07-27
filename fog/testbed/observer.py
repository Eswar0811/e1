"""Observer pattern: how :class:`fog.testbed.engine.SimulationEngine` reports
progress to everything that cares — CLI progress bars, structured logs, and
the Streamlit dashboard's live-run view — without those consumers being
wired into the engine directly.

This mirrors the existing ``EventCallback`` hook on
:class:`fog.core.processor.PacketProcessor`, generalized into a proper
subscribe/publish bus with multiple simultaneous observers.
"""

from __future__ import annotations

import json
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fog.logger.setup import get_logger

_log = get_logger("testbed")


@dataclass(slots=True)
class SimulationEvent:
    """One notable occurrence during a testbed run."""

    kind: str
    at: float
    payload: dict[str, Any] = field(default_factory=dict)


class SimulationObserver(ABC):
    """Anything that wants to react to :class:`SimulationEvent`\\ s."""

    @abstractmethod
    def notify(self, event: SimulationEvent) -> None:
        """Handle one published event."""


class EventBus:
    """Publishes :class:`SimulationEvent`\\ s to every subscribed observer."""

    def __init__(self) -> None:
        self._observers: list[SimulationObserver] = []

    def subscribe(self, observer: SimulationObserver) -> None:
        self._observers.append(observer)

    def unsubscribe(self, observer: SimulationObserver) -> None:
        if observer in self._observers:
            self._observers.remove(observer)

    def publish(self, event: SimulationEvent) -> None:
        for observer in tuple(self._observers):
            observer.notify(event)


class StatsObserver(SimulationObserver):
    """Running counters — the source of truth for CLI progress and live snapshots."""

    def __init__(self) -> None:
        self.sent = 0
        self.delivered = 0
        self.dropped = 0
        self.duplicates = 0
        self.channel_corrupted = 0
        self.auth_success = 0
        self.auth_fail = 0
        self.replay_detected = 0

    def notify(self, event: SimulationEvent) -> None:
        if event.kind == "packet_sent":
            self.sent += 1
        elif event.kind == "packet_dropped":
            self.dropped += 1
        elif event.kind == "packet_delivered":
            self.delivered += 1
            if event.payload.get("duplicate"):
                self.duplicates += 1
            if event.payload.get("corrupted"):
                self.channel_corrupted += 1
        elif event.kind == "auth_outcome":
            result = event.payload.get("auth_result")
            if result == "AUTH_SUCCESS":
                self.auth_success += 1
            else:
                self.auth_fail += 1
            if result == "AUTH_REPLAY":
                self.replay_detected += 1

    def snapshot(self) -> dict[str, int]:
        return {
            "sent": self.sent,
            "delivered": self.delivered,
            "dropped": self.dropped,
            "duplicates": self.duplicates,
            "channel_corrupted": self.channel_corrupted,
            "auth_success": self.auth_success,
            "auth_fail": self.auth_fail,
            "replay_detected": self.replay_detected,
        }


class LoggingObserver(SimulationObserver):
    """Forwards drops, auth failures, and node lifecycle events to structured logs."""

    _NOTABLE = {"packet_dropped", "node_down", "node_up", "node_reboot", "scenario_start", "scenario_end"}

    def notify(self, event: SimulationEvent) -> None:
        if event.kind in self._NOTABLE:
            _log.info("testbed event: %s at t=%.3fs %s", event.kind, event.at, event.payload)
        elif event.kind == "auth_outcome" and event.payload.get("auth_result") != "AUTH_SUCCESS":
            _log.warning(
                "testbed auth reject: node=%s result=%s reason=%s",
                event.payload.get("node_id"),
                event.payload.get("auth_result"),
                event.payload.get("reason"),
            )


class JsonSnapshotObserver(SimulationObserver):
    """Writes a periodic live-progress snapshot the Streamlit dashboard polls.

    This is the concrete "Observer pattern for dashboard updates" hook: the
    dashboard never talks to the engine directly, it just polls the small
    JSON file this observer keeps refreshed while a run is in progress.
    """

    def __init__(self, path: Path, stats: StatsObserver, run_id: str, scenario: str, every_n: int = 25) -> None:
        self._path = path
        self._stats = stats
        self._run_id = run_id
        self._scenario = scenario
        self._every_n = max(1, every_n)
        self._count = 0

    def notify(self, event: SimulationEvent) -> None:
        self._count += 1
        boundary = event.kind in ("scenario_start", "scenario_end")
        if not boundary and self._count % self._every_n != 0:
            return
        status = "running" if event.kind != "scenario_end" else "finished"
        payload = {
            "run_id": self._run_id,
            "scenario": self._scenario,
            "status": status,
            "simulated_time_s": event.at,
            "updated_at": time.time(),
            **self._stats.snapshot(),
        }
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
