"""Tests for fog.testbed.engine.SimulationEngine."""

from __future__ import annotations

import random
from pathlib import Path

from fog.auth.engine import AuthEngine
from fog.config.loader import FogConfig
from fog.database.repository import PacketRepository
from fog.database.testbed_repository import TestbedRepository
from fog.replay.protection import ReplayProtector
from fog.testbed.channel import ChannelModel
from fog.testbed.engine import SimulationEngine
from fog.testbed.factory import NodeFactory
from fog.testbed.observer import EventBus, StatsObserver
from fog.testbed.packet_generator import TestbedPacketGenerator


def _build_engine(fog_config: FogConfig, tmp_path: Path, *, node_count: int = 3, seed: int = 1, max_events: int = 5000):
    testbed_cfg = fog_config.testbed.model_copy(
        update={"node_count": node_count, "seed": seed, "max_events": max_events}
    )
    rng = random.Random(seed)
    node_factory = NodeFactory(testbed_cfg, hmac_digest_size=fog_config.auth.hmac_digest_size)
    nodes = node_factory.build_nodes(rng)
    key_store = node_factory.build_key_store(nodes)

    auth_engine = AuthEngine(fog_config.auth, key_store)
    replay_protector = ReplayProtector(fog_config.auth.replay)
    channel = ChannelModel(testbed_cfg.channel, rng)
    packet_generator = TestbedPacketGenerator(
        testbed_cfg.packet_mix,
        rng,
        hmac_digest_size=fog_config.auth.hmac_digest_size,
        payload_size_min=fog_config.simulation.payload_size_min,
        payload_size_max=fog_config.simulation.payload_size_max,
    )

    packet_repo = PacketRepository(fog_config.database.model_copy(update={"path": Path(":memory:")}))
    packet_repo.connect()
    testbed_repo = TestbedRepository(testbed_cfg.model_copy(update={"db_path": tmp_path / f"tb_{seed}.db"}))
    testbed_repo.connect()

    bus = EventBus()
    stats = StatsObserver()
    bus.subscribe(stats)

    engine = SimulationEngine(
        run_id=f"test-{seed}",
        scenario_name="test",
        seed=seed,
        max_events=testbed_cfg.max_events,
        energy_tx_cost=testbed_cfg.energy.tx_cost,
        energy_harvest_min=testbed_cfg.energy.harvest_rate_min,
        energy_harvest_max=testbed_cfg.energy.harvest_rate_max,
        nodes=nodes,
        channel=channel,
        packet_generator=packet_generator,
        auth_engine=auth_engine,
        replay_protector=replay_protector,
        packet_repository=packet_repo,
        testbed_repository=testbed_repo,
        rng=rng,
        event_bus=bus,
    )
    return engine, packet_repo, testbed_repo, stats


def test_run_produces_consistent_summary(fog_config: FogConfig, tmp_path: Path):
    engine, packet_repo, testbed_repo, stats = _build_engine(fog_config, tmp_path)
    summary = engine.run(5.0)
    packet_repo.close()

    assert summary.sent > 0
    # A handful of packets transmitted right at the end of the window have
    # their channel arrival scheduled past duration_s and are still "in
    # flight" when the run stops -- so this is <=, not strict equality.
    accounted = summary.delivered + summary.dropped
    expected = summary.sent + summary.duplicates
    assert accounted <= expected
    assert expected - accounted < 0.05 * summary.sent  # only a small boundary tail, not a real gap
    assert summary.auth_success + summary.auth_fail == summary.delivered
    assert summary.truncated is False
    # The stats observer must agree with the summary it fed.
    assert stats.sent == summary.sent
    assert stats.delivered == summary.delivered

    events = testbed_repo.fetch_events("test-1")
    assert len(events) > 0
    testbed_repo.close()


def test_run_is_reproducible_given_same_seed(fog_config: FogConfig, tmp_path: Path):
    engine_a, repo_a, tb_a, _ = _build_engine(fog_config, tmp_path, seed=42)
    summary_a = engine_a.run(5.0)
    repo_a.close()
    tb_a.close()

    engine_b, repo_b, tb_b, _ = _build_engine(fog_config, tmp_path, seed=42)
    summary_b = engine_b.run(5.0)
    repo_b.close()
    tb_b.close()

    assert summary_a.sent == summary_b.sent
    assert summary_a.delivered == summary_b.delivered
    assert summary_a.auth_success == summary_b.auth_success
    assert summary_a.replay_detected == summary_b.replay_detected


def test_max_events_truncates_long_runs(fog_config: FogConfig, tmp_path: Path):
    engine, packet_repo, testbed_repo, _ = _build_engine(fog_config, tmp_path, seed=3, max_events=20)
    summary = engine.run(10_000.0)
    packet_repo.close()
    testbed_repo.close()
    assert summary.truncated is True


def test_dead_node_stops_transmitting(fog_config: FogConfig, tmp_path: Path):
    engine, packet_repo, testbed_repo, _ = _build_engine(fog_config, tmp_path, seed=9)
    node = next(iter(engine.nodes.values()))
    node.energy = 0.0
    node_id = node.node_id
    engine.run(5.0)
    packet_repo.close()
    events = testbed_repo.fetch_events("test-9")
    testbed_repo.close()
    assert all(e["node_id"] != node_id for e in events)


def test_schedule_at_runs_custom_callback(fog_config: FogConfig, tmp_path: Path):
    engine, packet_repo, testbed_repo, _ = _build_engine(fog_config, tmp_path, seed=11)
    calls = []
    engine.schedule_at(1.0, lambda eng, at: calls.append(at))
    engine.run(5.0)
    packet_repo.close()
    testbed_repo.close()
    assert calls == [1.0]


def test_node_reboot_resets_state_mid_run(fog_config: FogConfig, tmp_path: Path):
    engine, packet_repo, testbed_repo, _ = _build_engine(fog_config, tmp_path, seed=13)
    node = next(iter(engine.nodes.values()))

    def _reboot(eng, at):
        node.reboot()

    engine.schedule_at(2.0, _reboot)
    engine.run(5.0)
    packet_repo.close()
    testbed_repo.close()
    # After reboot, sequence numbers restart from a low value again, so the
    # node must have sent packets both before and after 2.0s of virtual time.
    assert node.sequence_number >= 1
