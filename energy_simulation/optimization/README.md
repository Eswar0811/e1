# energy_simulation/optimization (Phase E6)

The Lyapunov drift-plus-penalty decision engine, with pluggable strategies so
future algorithms can be compared without touching the simulator.

- `lyapunov.py`
  - `LyapunovStrategy` -- maintains a virtual energy-deficit queue
    `Q(t) = max(0, target - soc)` and each opportunity minimizes
    `Q(t)*energy_cost(a) - V*security_value(a)` over the tier action set.
    Large `V` favors security; small `V` favors survival. Critical/high
    packets are forced out regardless of backlog.
  - `GreedyStrategy` -- always the strongest tier the SoC policy allows
    (ablation baseline).
  - `ThresholdStrategy` -- transmit only above a fixed SoC (simplest baseline).
  - `create_optimizer(auth)` dispatches on `auth.optimizer.strategy`.

Reported metrics: Lyapunov drift, queue backlog, control decision, average
energy reserve.

## Example

```bash
energysim compare        # runs all three strategies on one workload
```
