# energy_simulation/simulator (Phase E7)

The multi-node simulation engine. Drives 1..1000 nodes over a configurable
duration at a configurable timestep with a deterministic master seed.

- `engine.py` -- `SimulationEngine.run()` returns a `SimulationResult` holding
  every node's `NodeResult` (full trace + summary) plus the resolved config.
  Each node gets its own child RNG stream via
  `numpy.random.SeedSequence.spawn`, so runs are reproducible and nodes are
  independent. `progress=True` renders a Rich progress bar.

## Example

```python
from energy_simulation.config.loader import load_full_config
from energy_simulation.simulator.engine import SimulationEngine
cfg = load_full_config()
cfg.simulation = cfg.simulation.model_copy(update={"num_nodes": 10})
result = SimulationEngine(cfg).run(progress=True)
print(result.num_nodes, result.timesteps)
```
