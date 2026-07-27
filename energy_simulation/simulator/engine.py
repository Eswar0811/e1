"""Phase E7 -- the multi-node simulation engine.

Drives 1..1000 nodes over a configurable duration at a configurable timestep,
with a deterministic master seed. Each timestep:

    for each node:
        harvest sample  ->  node.step()  ->  StepRecord

Every node has its own harvester RNG stream derived from the master seed via
``numpy.random.SeedSequence.spawn`` so results are reproducible and independent
across nodes. The engine returns a :class:`SimulationResult` holding every
node's trace plus the resolved config -- the single object the analytics,
reporting, and visualization layers consume.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from energy_simulation.config.loader import EnergyConfig
from energy_simulation.core.models import NodeResult
from energy_simulation.harvesting.models import create_harvester
from energy_simulation.node.state_machine import Node


@dataclass(slots=True)
class SimulationResult:
    """Complete output of a run: one :class:`NodeResult` per node + the config."""

    config: EnergyConfig
    node_results: list[NodeResult] = field(default_factory=list)
    timesteps: int = 0
    duration_s: float = 0.0
    timestep_s: float = 1.0

    @property
    def num_nodes(self) -> int:
        return len(self.node_results)


class SimulationEngine:
    """Deterministic fixed-step simulator over a fleet of harvesting nodes."""

    def __init__(self, config: EnergyConfig) -> None:
        self.config = config

    def run(self, progress: bool = False) -> SimulationResult:
        sim = self.config.simulation
        master = np.random.SeedSequence(sim.seed)
        node_seeds = master.spawn(sim.num_nodes)

        nodes: list[Node] = []
        harvesters = []
        for node_id, seed_seq in enumerate(node_seeds):
            # Two independent child streams per node: one for node/traffic
            # logic, one for harvester weather noise.
            node_stream, harvest_stream = seed_seq.spawn(2)
            node = Node(node_id, self.config, seed=int(node_stream.generate_state(1)[0]))
            nodes.append(node)
            harvesters.append(create_harvester(self.config.harvesting, np.random.default_rng(harvest_stream)))

        n_steps = int(round(sim.duration_s / sim.timestep_s))
        dt = sim.timestep_s
        iterator = range(n_steps)
        if progress:
            iterator = self._with_progress(iterator, n_steps)

        for step in iterator:
            t_s = step * dt
            for node, harvester in zip(nodes, harvesters):
                sample = harvester.sample(t_s, dt)
                node.step(sample, t_s, dt)

        return SimulationResult(
            config=self.config,
            node_results=[node.finalize() for node in nodes],
            timesteps=n_steps,
            duration_s=sim.duration_s,
            timestep_s=dt,
        )

    @staticmethod
    def _with_progress(iterator: range, total: int):  # noqa: ANN205
        try:
            from rich.progress import track

            return track(iterator, total=total, description="simulating")
        except ImportError:  # pragma: no cover - rich is a declared dependency
            return iterator
