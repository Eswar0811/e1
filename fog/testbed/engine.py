"""The discrete-event multi-node simulation engine (Phase C / C4).

Runs on a *virtual* clock advanced by a min-heap of scheduled events rather
than real ``time.sleep()`` calls (unlike :class:`fog.io.simulation_source.
SimulationPacketSource`, which paces itself in real time because it feeds a
live pipeline). That means a "run for 1 day" scenario finishes in however
long it takes Python to process the resulting events, not literally a day —
essential once you multiply "up to 100 nodes" by "up to days" of traffic.

Every delivered frame is fed through the *real*
:class:`fog.core.processor.PacketProcessor` (auth, replay-protection,
persistence, ACK, logging) — this module only decides *when* nodes transmit
and what the channel does to each transmission; it never re-implements
authentication or replay-detection logic.

See ``fog/docs/simulation_guide.md`` for the one deliberate limitation this
design accepts: because ``PacketProcessor.process_frame`` always evaluates
timestamp drift against the real wall clock (not the virtual one), only
packets explicitly backdated by :mod:`fog.testbed.packet_types` (the
"delayed" kind) exercise that defense meaningfully during a fast run.
"""

from __future__ import annotations

import heapq
import itertools
import random
import time
from collections.abc import Callable
from dataclasses import dataclass

from fog.auth.engine import AuthEngine
from fog.core.processor import PacketProcessor
from fog.database.repository import PacketRepository
from fog.database.testbed_repository import TestbedEventRecord, TestbedRepository
from fog.io.base import RawFrame
from fog.protocol.ack import AckGenerator
from fog.protocol.enums import AuthResult, ParserFormat
from fog.replay.protection import ReplayProtector
from fog.testbed.channel import ChannelModel
from fog.testbed.node import VirtualNode
from fog.testbed.observer import EventBus, SimulationEvent
from fog.testbed.packet_generator import TestbedPacketGenerator

_TX = "tx"
_ARRIVAL = "arrival"
_CUSTOM = "custom"
_COMMIT_EVERY = 500

ScheduledCallback = Callable[["SimulationEngine", float], None]


@dataclass(slots=True)
class RunSummary:
    """Aggregate counters returned by :meth:`SimulationEngine.run`."""

    run_id: str
    scenario: str
    node_count: int
    duration_s: float
    seed: int | None
    sent: int
    delivered: int
    dropped: int
    duplicates: int
    auth_success: int
    auth_fail: int
    replay_detected: int
    wall_clock_s: float
    truncated: bool


class SimulationEngine:
    """Owns the virtual clock, the node population, and the reused auth/replay pipeline."""

    def __init__(
        self,
        *,
        run_id: str,
        scenario_name: str,
        seed: int | None,
        max_events: int,
        energy_tx_cost: float,
        energy_harvest_min: float,
        energy_harvest_max: float,
        nodes: list[VirtualNode],
        channel: ChannelModel,
        packet_generator: TestbedPacketGenerator,
        auth_engine: AuthEngine,
        replay_protector: ReplayProtector,
        packet_repository: PacketRepository,
        testbed_repository: TestbedRepository,
        rng: random.Random,
        event_bus: EventBus | None = None,
        fog_node_id: int = 0,
        modifiers: Callable[[VirtualNode, random.Random], dict] | None = None,
    ) -> None:
        self.run_id = run_id
        self.scenario_name = scenario_name
        self.seed = seed
        self.max_events = max_events
        self._modifiers = modifiers or (lambda node, rng: {})
        self._energy_tx_cost = energy_tx_cost
        self._energy_harvest_min = energy_harvest_min
        self._energy_harvest_max = energy_harvest_max
        self.nodes: dict[int, VirtualNode] = {node.node_id: node for node in nodes}
        self._channel = channel
        self._generator = packet_generator
        self._processor = PacketProcessor(
            auth_engine=auth_engine,
            replay_protector=replay_protector,
            repository=packet_repository,
            ack_generator=AckGenerator(fog_node_id=fog_node_id),
        )
        self._testbed_repo = testbed_repository
        self._rng = rng
        self.bus = event_bus or EventBus()

        self._heap: list[tuple[float, int, str, object]] = []
        self._tiebreak = itertools.count()
        self._clock = 0.0
        self._events_processed = 0

        self.sent = 0
        self.delivered = 0
        self.dropped = 0
        self.duplicates = 0
        self.auth_success = 0
        self.auth_fail = 0
        self.replay_detected = 0

    # ------------------------------------------------------------------ #
    # Scheduling — the public surface Scenario objects use to inject
    # node-lifecycle effects (reboot, down/up, ...) without the engine
    # needing to know what any particular scenario does.
    # ------------------------------------------------------------------ #
    def schedule_at(self, at: float, callback: ScheduledCallback) -> None:
        heapq.heappush(self._heap, (at, next(self._tiebreak), _CUSTOM, callback))

    def _schedule_tx(self, node_id: int, at: float) -> None:
        heapq.heappush(self._heap, (at, next(self._tiebreak), _TX, node_id))

    def _schedule_arrival(self, at: float, payload: tuple) -> None:
        heapq.heappush(self._heap, (at, next(self._tiebreak), _ARRIVAL, payload))

    # ------------------------------------------------------------------ #
    # Run loop
    # ------------------------------------------------------------------ #
    def run(self, duration_s: float) -> RunSummary:
        wall_start = time.time()
        self.bus.publish(
            SimulationEvent(
                kind="scenario_start", at=0.0, payload={"run_id": self.run_id, "scenario": self.scenario_name}
            )
        )

        for node in self.nodes.values():
            self._schedule_tx(node.node_id, self._rng.uniform(0.0, node.schedule_interval_s))

        truncated = False
        while self._heap:
            at, _, kind, data = heapq.heappop(self._heap)
            if at > duration_s:
                break
            self._clock = at
            if self._events_processed >= self.max_events:
                truncated = True
                break
            self._events_processed += 1

            if kind == _TX:
                self._handle_tx(int(data), at)
            elif kind == _ARRIVAL:
                self._handle_arrival(data, at)
            else:
                data(self, at)

        self._testbed_repo.commit()
        self.bus.publish(SimulationEvent(kind="scenario_end", at=self._clock, payload={"run_id": self.run_id}))

        return RunSummary(
            run_id=self.run_id,
            scenario=self.scenario_name,
            node_count=len(self.nodes),
            duration_s=duration_s,
            seed=self.seed,
            sent=self.sent,
            delivered=self.delivered,
            dropped=self.dropped,
            duplicates=self.duplicates,
            auth_success=self.auth_success,
            auth_fail=self.auth_fail,
            replay_detected=self.replay_detected,
            wall_clock_s=time.time() - wall_start,
            truncated=truncated,
        )

    # ------------------------------------------------------------------ #
    # Event handlers
    # ------------------------------------------------------------------ #
    def _handle_tx(self, node_id: int, at: float) -> None:
        node = self.nodes[node_id]
        # Always reschedule, even while the node is down/dead, so it can
        # resume the instant a scenario brings it back up.
        self._schedule_tx(node_id, at + node.schedule_interval_s)

        if not node.alive or node.energy <= 0.0:
            return
        if node.loss_probability and self._rng.random() < node.loss_probability:
            return

        modifiers = self._modifiers(node, self._rng)
        generated = self._generator.generate(node, **modifiers)
        node.packets_sent += 1
        self.sent += 1
        node.tick_energy(self._rng, self._energy_tx_cost, self._energy_harvest_min, self._energy_harvest_max)
        self.bus.publish(
            SimulationEvent(kind="packet_sent", at=at, payload={"node_id": node_id, "kind": generated.kind.value})
        )

        deliveries = self._channel.transmit(generated)
        if not deliveries or not deliveries[0].outcome.delivered:
            reason = deliveries[0].outcome.drop_reason if deliveries else "unknown"
            self.dropped += 1
            self._testbed_repo.insert_event(
                TestbedEventRecord(
                    run_id=self.run_id,
                    node_id=node_id,
                    packet_kind=generated.kind.value,
                    sent_at=at,
                    delivered=False,
                    packet_size=len(generated.raw),
                    drop_reason=reason,
                    ground_truth_attack=generated.ground_truth_attack,
                    energy=node.energy,
                )
            )
            self.bus.publish(
                SimulationEvent(kind="packet_dropped", at=at, payload={"node_id": node_id, "reason": reason})
            )
            return

        for delivery in deliveries:
            self._schedule_arrival(at + delivery.arrival_offset_s, (generated, delivery, node_id, at))

    def _handle_arrival(self, payload: tuple, at: float) -> None:
        generated, delivery, node_id, sent_at = payload
        node = self.nodes[node_id]
        self.delivered += 1
        if delivery.outcome.duplicate:
            self.duplicates += 1
        self.bus.publish(
            SimulationEvent(
                kind="packet_delivered",
                at=at,
                payload={
                    "node_id": node_id,
                    "duplicate": delivery.outcome.duplicate,
                    "corrupted": delivery.outcome.corrupted,
                    "out_of_order": delivery.outcome.out_of_order,
                },
            )
        )

        frame = RawFrame(
            data=delivery.raw,
            format_hint=ParserFormat.BINARY,
            source_meta={
                "node_id": node_id,
                "ground_truth_attack": generated.ground_truth_attack,
                "energy": node.energy,
            },
        )
        outcome = self._processor.process_frame(frame)
        auth_result_name = outcome.auth_result.name if outcome.auth_result is not None else "PARSE_ERROR"
        if outcome.accepted:
            self.auth_success += 1
        else:
            self.auth_fail += 1
        if outcome.auth_result == AuthResult.AUTH_REPLAY:
            self.replay_detected += 1

        self._testbed_repo.insert_event(
            TestbedEventRecord(
                run_id=self.run_id,
                node_id=node_id,
                packet_kind=generated.kind.value,
                sent_at=sent_at,
                arrival_at=at,
                delivered=True,
                packet_size=len(delivery.raw),
                corrupted=delivery.outcome.corrupted,
                duplicate=delivery.outcome.duplicate,
                out_of_order=delivery.outcome.out_of_order,
                delay_ms=delivery.outcome.delay_ms,
                auth_result=auth_result_name,
                auth_reason=outcome.reason,
                ground_truth_attack=generated.ground_truth_attack,
                energy=node.energy,
                latency_ms=outcome.latency_ms,
            )
        )
        if self._events_processed % _COMMIT_EVERY == 0:
            self._testbed_repo.commit()

        self.bus.publish(
            SimulationEvent(
                kind="auth_outcome",
                at=at,
                payload={"node_id": node_id, "auth_result": auth_result_name, "reason": outcome.reason},
            )
        )
