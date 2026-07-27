from __future__ import annotations

import numpy as np

from energy_simulation.config.loader import EnergyConfig
from energy_simulation.core.models import HarvestSample, NodeState, StepRecord
from energy_simulation.harvesting.models import create_harvester
from energy_simulation.node.state_machine import Node
from energy_simulation.simulator.engine import SimulationEngine


def _run_node(cfg: EnergyConfig, n_steps: int, dt: float) -> Node:
    node = Node(0, cfg, seed=1)
    harvester = create_harvester(cfg.harvesting, np.random.default_rng(1))
    for step in range(n_steps):
        t = step * dt
        node.step(harvester.sample(t, dt), t, dt)
    node.finalize()
    return node


def test_node_step_emits_record(fast_config: EnergyConfig):
    node = Node(0, fast_config, seed=1)
    rec = node.step(HarvestSample(0.0, 500.0, 0.5, 0.5, 0.2), 0.0, 1.0)
    assert isinstance(rec, StepRecord)
    assert rec.node_id == 0
    assert 0.0 <= rec.soc <= 1.0


def test_node_boots_then_operates(fast_config: EnergyConfig):
    node = _run_node(fast_config, n_steps=30, dt=60.0)
    states = {r.state for r in node.result.records}
    assert NodeState.BOOT not in states or NodeState.SENSE in states
    assert node.result.lifetime_s is not None


def test_node_browns_out_without_energy(default_config: EnergyConfig):
    # Zero harvesting: the node must eventually shut down.
    cfg = default_config
    cfg.harvesting = cfg.harvesting.model_copy(update={"model": "constant", "constant_irradiance_w_m2": 0.0})
    node = _run_node(cfg, n_steps=2000, dt=60.0)
    assert node.result.brownouts >= 1
    assert any(r.state is NodeState.SHUTDOWN for r in node.result.records)


def test_node_recovers_after_harvest(default_config: EnergyConfig):
    cfg = default_config
    cfg.harvesting = cfg.harvesting.model_copy(update={"model": "constant", "constant_irradiance_w_m2": 800.0})
    node = _run_node(cfg, n_steps=500, dt=60.0)
    # With strong constant harvest, SoC should climb back up.
    assert node.result.total_harvested_j > 0
    assert max(r.soc for r in node.result.records) > 0.5


def test_energy_denial_drains_faster():
    from energy_simulation.config.loader import load_full_config

    base = load_full_config()
    base.harvesting = base.harvesting.model_copy(update={"model": "constant", "constant_irradiance_w_m2": 0.0})
    baseline = _run_node(base, n_steps=300, dt=10.0)

    attacked_cfg = load_full_config()
    attacked_cfg.harvesting = attacked_cfg.harvesting.model_copy(
        update={"model": "constant", "constant_irradiance_w_m2": 0.0}
    )
    denial = attacked_cfg.simulation.energy_denial.model_copy(
        update={"enabled": True, "start_s": 0.0, "duration_s": 1e9, "forced_rx_per_s": 5.0}
    )
    attacked_cfg.simulation = attacked_cfg.simulation.model_copy(update={"energy_denial": denial})
    attacked = _run_node(attacked_cfg, n_steps=300, dt=10.0)

    # Attacked node consumes at least as much energy as the same node unattacked.
    assert attacked.result.total_consumed_j >= baseline.result.total_consumed_j


def test_engine_determinism(fast_config: EnergyConfig):
    r1 = SimulationEngine(fast_config).run()
    r2 = SimulationEngine(fast_config).run()
    a = r1.node_results[0]
    b = r2.node_results[0]
    assert a.total_consumed_j == b.total_consumed_j
    assert a.packets_delivered == b.packets_delivered


def test_engine_multinode_shapes(fast_config: EnergyConfig):
    result = SimulationEngine(fast_config).run()
    assert result.num_nodes == fast_config.simulation.num_nodes
    for nr in result.node_results:
        assert len(nr.records) == result.timesteps
