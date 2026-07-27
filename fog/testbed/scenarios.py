"""The ten test scenarios (Phase C / C5) and the orchestrator that runs one
end to end: build nodes -> run the engine -> analyze -> auto-generate every
requested report format.

Each :class:`Scenario` is a small, self-contained configuration + node/
engine-effects policy — the discrete-event engine (:mod:`fog.testbed.
engine`) has no knowledge of what "node reboot" or "high traffic" mean; it
only knows how to run whatever config and hooks a scenario hands it. New
scenarios are added by writing one more :class:`Scenario` subclass and
registering it in :data:`SCENARIO_REGISTRY` — nothing else changes, the same
"one switch point" discipline the rest of this codebase already follows for
transport type and key provider.
"""

from __future__ import annotations

import random
import time
import uuid
from abc import ABC
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar

from fog.auth.engine import AuthEngine
from fog.config.loader import FogConfig
from fog.config.schema import TestbedConfig
from fog.database.repository import PacketRepository
from fog.database.testbed_repository import ScenarioRunRecord, TestbedRepository
from fog.replay.protection import ReplayProtector
from fog.testbed.analytics import TestbedAnalytics
from fog.testbed.channel import ChannelModel
from fog.testbed.engine import RunSummary, SimulationEngine
from fog.testbed.factory import NodeFactory
from fog.testbed.node import VirtualNode
from fog.testbed.observer import EventBus, JsonSnapshotObserver, LoggingObserver, SimulationEvent, StatsObserver
from fog.testbed.packet_generator import TestbedPacketGenerator
from fog.testbed.reports import ReportGenerator, ReportPaths


class Scenario(ABC):
    """One reproducible test condition: a config transform plus optional node/engine effects."""

    name: ClassVar[str]
    description: ClassVar[str]
    default_duration_s: ClassVar[float] = 60.0

    def configure(self, base: TestbedConfig) -> TestbedConfig:
        """Return the (possibly modified) config this scenario runs under."""
        return base

    def apply_node_effects(self, nodes: list[VirtualNode], rng: random.Random) -> None:
        """Optional one-time mutation of the freshly built node population."""

    def apply_engine_effects(self, engine: SimulationEngine, rng: random.Random, duration_s: float) -> None:
        """Optional hook to schedule lifecycle events (reboot, down/up, ...)."""

    def modifiers(self, node: VirtualNode, rng: random.Random) -> dict[str, bool]:
        """Optional per-transmission override passed to the packet generator."""
        return {}


class NormalOperationScenario(Scenario):
    """Baseline: default channel and packet mix, everything well-behaved."""

    name = "normal_operation"
    description = "Default channel + packet mix; establishes the baseline PDR/latency/energy profile."


class ReplayAttackScenario(Scenario):
    """A large share of traffic is a verbatim replay of earlier legitimate frames."""

    name = "replay_attack"
    description = "Elevated replay-packet ratio; scores the sliding window / nonce / sequence caches."

    def configure(self, base: TestbedConfig) -> TestbedConfig:
        mix = base.packet_mix.model_copy(update={"normal": 0.55, "replay": 0.35, "corrupted": 0.02, "tampered": 0.02})
        return base.model_copy(update={"packet_mix": mix})


class AuthenticationFailureScenario(Scenario):
    """A share of otherwise-normal packets are signed with the wrong key."""

    name = "authentication_failure"
    description = "Packets periodically signed with the wrong key; scores the HMAC tag check in isolation."

    _WRONG_KEY_PROBABILITY = 0.20

    def configure(self, base: TestbedConfig) -> TestbedConfig:
        mix = base.packet_mix.model_copy(update={"normal": 0.90, "replay": 0.02, "corrupted": 0.02, "tampered": 0.02})
        return base.model_copy(update={"packet_mix": mix})

    def modifiers(self, node: VirtualNode, rng: random.Random) -> dict[str, bool]:
        if rng.random() < self._WRONG_KEY_PROBABILITY:
            return {"force_wrong_key": True}
        return {}


class NonceReuseScenario(Scenario):
    """A share of otherwise-normal packets deliberately reuse the node's last nonce."""

    name = "nonce_reuse"
    description = "Packets periodically reuse a previous nonce with a fresh sequence/payload; scores the nonce cache."

    _NONCE_REUSE_PROBABILITY = 0.20

    def configure(self, base: TestbedConfig) -> TestbedConfig:
        mix = base.packet_mix.model_copy(update={"normal": 0.90, "replay": 0.02, "corrupted": 0.02, "tampered": 0.02})
        return base.model_copy(update={"packet_mix": mix})

    def modifiers(self, node: VirtualNode, rng: random.Random) -> dict[str, bool]:
        if rng.random() < self._NONCE_REUSE_PROBABILITY:
            return {"force_nonce_reuse": True}
        return {}


class PacketCorruptionScenario(Scenario):
    """Elevated corrupted/tampered/malformed packet ratio and channel bit-error rate."""

    name = "packet_corruption"
    description = "Elevated corrupted/tampered/malformed traffic plus a noisier channel; scores CRC + tag checks."

    def configure(self, base: TestbedConfig) -> TestbedConfig:
        mix = base.packet_mix.model_copy(
            update={"normal": 0.55, "corrupted": 0.18, "tampered": 0.15, "malformed": 0.08, "replay": 0.0}
        )
        channel = base.channel.model_copy(
            update={"corruption_probability": min(0.25, base.channel.corruption_probability * 8)}
        )
        return base.model_copy(update={"packet_mix": mix, "channel": channel})


class NodeRebootScenario(Scenario):
    """A random subset of nodes power-cycle mid-run, losing their volatile replay state."""

    name = "node_reboot"
    description = "Random nodes reboot mid-run (sequence/nonce state resets); tests replay defenses across a reboot."

    _REBOOT_FRACTION = 0.4

    def apply_engine_effects(self, engine: SimulationEngine, rng: random.Random, duration_s: float) -> None:
        node_ids = list(engine.nodes.keys())
        rebooting = rng.sample(node_ids, k=max(1, int(len(node_ids) * self._REBOOT_FRACTION)))
        for node_id in rebooting:
            at = rng.uniform(0.1, 0.9) * duration_s
            engine.schedule_at(at, self._make_reboot(node_id))

    @staticmethod
    def _make_reboot(node_id: int):
        def _reboot(engine: SimulationEngine, at: float) -> None:
            node = engine.nodes.get(node_id)
            if node is not None:
                node.reboot()
                engine.bus.publish(SimulationEvent(kind="node_reboot", at=at, payload={"node_id": node_id}))

        return _reboot


class HighTrafficScenario(Scenario):
    """Every node transmits several times faster than the baseline rate."""

    name = "high_traffic"
    description = "5x packet rate per node; stresses throughput, queueing, and processing latency."

    def configure(self, base: TestbedConfig) -> TestbedConfig:
        return base.model_copy(update={"packet_rate_hz": base.packet_rate_hz * 5.0})


class LowEnergyScenario(Scenario):
    """Nodes start low on energy and harvest far less than they spend per transmission."""

    name = "low_energy"
    description = "Energy budget deliberately unsustainable; tests behavior as nodes run out of power mid-run."

    def configure(self, base: TestbedConfig) -> TestbedConfig:
        energy = base.energy.model_copy(
            update={
                "energy_start_min": 5.0,
                "energy_start_max": 20.0,
                "harvest_rate_min": 0.0,
                "harvest_rate_max": max(0.1, base.energy.tx_cost * 0.3),
            }
        )
        return base.model_copy(update={"energy": energy})


class CongestionScenario(Scenario):
    """More nodes, a faster rate, and a lossier/jitterier channel — a crowded gateway."""

    name = "congestion"
    description = "Increased node density, traffic rate, and channel loss/jitter together — a crowded gateway."

    def configure(self, base: TestbedConfig) -> TestbedConfig:
        channel = base.channel.model_copy(
            update={
                "loss_probability": min(0.5, base.channel.loss_probability * 6),
                "jitter_ms": base.channel.jitter_ms * 4,
                "delay_ms_max": base.channel.delay_ms_max * 3,
            }
        )
        return base.model_copy(
            update={
                "node_count": max(base.node_count, 20),
                "packet_rate_hz": base.packet_rate_hz * 3.0,
                "channel": channel,
            }
        )


class RandomFailuresScenario(Scenario):
    """Nodes randomly drop offline and come back throughout the run; channel loss is elevated."""

    name = "random_failures"
    description = "Nodes randomly go down/up and some links get a persistently higher loss rate."

    _DOWN_FRACTION = 0.3

    def configure(self, base: TestbedConfig) -> TestbedConfig:
        channel = base.channel.model_copy(update={"loss_probability": min(0.4, base.channel.loss_probability * 3)})
        return base.model_copy(update={"channel": channel})

    def apply_node_effects(self, nodes: list[VirtualNode], rng: random.Random) -> None:
        for node in nodes:
            if rng.random() < 0.25:
                node.loss_probability = rng.uniform(0.1, 0.4)

    def apply_engine_effects(self, engine: SimulationEngine, rng: random.Random, duration_s: float) -> None:
        node_ids = list(engine.nodes.keys())
        failing = rng.sample(node_ids, k=max(1, int(len(node_ids) * self._DOWN_FRACTION)))
        for node_id in failing:
            down_at = rng.uniform(0.1, 0.6) * duration_s
            up_at = down_at + rng.uniform(0.05, 0.3) * duration_s
            engine.schedule_at(down_at, self._make_toggle(node_id, up=False))
            engine.schedule_at(up_at, self._make_toggle(node_id, up=True))

    @staticmethod
    def _make_toggle(node_id: int, *, up: bool):
        def _toggle(engine: SimulationEngine, at: float) -> None:
            node = engine.nodes.get(node_id)
            if node is not None:
                node.set_up() if up else node.set_down()

        return _toggle


SCENARIO_REGISTRY: dict[str, type[Scenario]] = {
    scenario_cls.name: scenario_cls
    for scenario_cls in (
        NormalOperationScenario,
        ReplayAttackScenario,
        AuthenticationFailureScenario,
        NonceReuseScenario,
        PacketCorruptionScenario,
        NodeRebootScenario,
        HighTrafficScenario,
        LowEnergyScenario,
        CongestionScenario,
        RandomFailuresScenario,
    )
}


def create_scenario(name: str) -> Scenario:
    """Factory: the single place scenario names resolve to instances."""
    scenario_cls = SCENARIO_REGISTRY.get(name)
    if scenario_cls is None:
        available = ", ".join(sorted(SCENARIO_REGISTRY))
        raise ValueError(f"unknown scenario {name!r}; available: {available}")
    return scenario_cls()


def list_scenarios() -> list[tuple[str, str]]:
    return [(cls.name, cls.description) for cls in SCENARIO_REGISTRY.values()]


@dataclass(slots=True)
class RunResult:
    run_id: str
    run_dir: Path
    summary: RunSummary
    analytics_summary: dict
    report_paths: ReportPaths


class ScenarioRunner:
    """Wires config -> nodes -> engine -> analytics -> reports for one scenario run.

    This is the orchestration layer the CLI (``fog testbed run``) drives —
    everything it needs (auth engine, replay protector, key store, isolated
    per-run database) is assembled here from one already-loaded
    :class:`~fog.config.loader.FogConfig`, mirroring how
    :func:`fog.core.bootstrap.build_stack` is the single wiring entrypoint
    for the live pipeline.
    """

    def __init__(self, config: FogConfig) -> None:
        self._config = config

    def run(
        self,
        scenario_name: str,
        *,
        node_count: int | None = None,
        duration_s: float | None = None,
        seed: int | None = None,
        formats: list[str] | None = None,
        max_events: int | None = None,
    ) -> RunResult:
        scenario = create_scenario(scenario_name)
        testbed_cfg = scenario.configure(self._config.testbed)

        overrides: dict[str, object] = {}
        if node_count is not None:
            overrides["node_count"] = node_count
        if seed is not None:
            overrides["seed"] = seed
        if max_events is not None:
            overrides["max_events"] = max_events
        if overrides:
            testbed_cfg = testbed_cfg.model_copy(update=overrides)

        duration = duration_s if duration_s is not None else scenario.default_duration_s
        run_id = f"{scenario_name}_{int(time.time())}_{uuid.uuid4().hex[:8]}"
        rng = random.Random(testbed_cfg.seed)

        node_factory = NodeFactory(testbed_cfg, hmac_digest_size=self._config.auth.hmac_digest_size)
        nodes = node_factory.build_nodes(rng)
        scenario.apply_node_effects(nodes, rng)
        key_store = node_factory.build_key_store(nodes)

        auth_engine = AuthEngine(self._config.auth, key_store)
        replay_protector = ReplayProtector(self._config.auth.replay)
        channel = ChannelModel(testbed_cfg.channel, rng)
        packet_generator = TestbedPacketGenerator(
            testbed_cfg.packet_mix,
            rng,
            hmac_digest_size=self._config.auth.hmac_digest_size,
            payload_size_min=self._config.simulation.payload_size_min,
            payload_size_max=self._config.simulation.payload_size_max,
        )

        run_dir = Path(testbed_cfg.output_dir) / run_id
        run_dir.mkdir(parents=True, exist_ok=True)

        # In-memory: PacketRepository.insert() commits on every row (fine for
        # the live single-stream pipeline), which would dominate wall-clock
        # time at testbed scale (up to 100 nodes x days of virtual traffic).
        # The real auth/replay/ACK/logging pipeline still runs in full for
        # every packet — only the on-disk persistence of that side-effect
        # table is skipped, since fog.testbed.analytics is built entirely
        # from testbed_events, not from the packets table.
        packet_db_config = self._config.database.model_copy(
            update={"path": Path(":memory:"), "export_dir": run_dir / "exports"}
        )
        packet_repository = PacketRepository(packet_db_config)
        packet_repository.connect()

        testbed_repository = TestbedRepository(testbed_cfg)
        testbed_repository.connect()
        testbed_repository.start_run(
            ScenarioRunRecord(
                run_id=run_id,
                scenario=scenario_name,
                node_count=len(nodes),
                duration_s=duration,
                seed=testbed_cfg.seed,
                started_at=time.time(),
                config=testbed_cfg.model_dump(mode="json"),
            )
        )

        bus = EventBus()
        stats_observer = StatsObserver()
        bus.subscribe(stats_observer)
        bus.subscribe(LoggingObserver())
        bus.subscribe(JsonSnapshotObserver(run_dir / "live_status.json", stats_observer, run_id, scenario_name))

        try:
            engine = SimulationEngine(
                run_id=run_id,
                scenario_name=scenario_name,
                seed=testbed_cfg.seed,
                max_events=testbed_cfg.max_events,
                energy_tx_cost=testbed_cfg.energy.tx_cost,
                energy_harvest_min=testbed_cfg.energy.harvest_rate_min,
                energy_harvest_max=testbed_cfg.energy.harvest_rate_max,
                nodes=nodes,
                channel=channel,
                packet_generator=packet_generator,
                auth_engine=auth_engine,
                replay_protector=replay_protector,
                packet_repository=packet_repository,
                testbed_repository=testbed_repository,
                rng=rng,
                event_bus=bus,
                fog_node_id=self._config.app.fog_node_id,
                modifiers=scenario.modifiers,
            )
            scenario.apply_engine_effects(engine, rng, duration)

            summary = engine.run(duration)
        finally:
            packet_repository.close()

        analytics = TestbedAnalytics(testbed_repository.fetch_events(run_id))
        analytics_summary = analytics.summary_table()
        testbed_repository.finish_run(run_id, analytics_summary)

        report_paths = ReportGenerator().generate(
            run_dir=run_dir,
            analytics=analytics,
            run_summary=summary,
            formats=formats or testbed_cfg.report_formats,
        )
        testbed_repository.close()

        return RunResult(
            run_id=run_id,
            run_dir=run_dir,
            summary=summary,
            analytics_summary=analytics_summary,
            report_paths=report_paths,
        )
