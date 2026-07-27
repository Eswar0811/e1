# energy_simulation/core

The boundary types every pipeline stage shares, plus numeric primitives. This
package fabricates no physics -- it only defines the data that flows between
`harvesting`, `storage`, `node`, `authentication`, `optimization`, `simulator`,
and `analytics`.

- `models.py` -- `HarvestSample`, `Packet`, `AuthDecision`, `StepRecord` (one
  tidy telemetry row per timestep -- the single type analytics/plots consume),
  `NodeResult`, and the `NodeState` / `PacketPriority` enums.
- `math_utils.py` -- unit conversions (`mah_to_joules`, capacitor E<->V),
  `clamp`, `wilson_score_interval`, `running_mean`.

Units everywhere: energy in joules (J), power in watts (W), time in seconds
(s), voltage in volts (V), state-of-charge a dimensionless 0..1 fraction.

## Example

```python
from energy_simulation.core.math_utils import capacitor_energy_j
print(capacitor_energy_j(1.0, 2.5))   # 0.5*C*V^2 = 3.125 J
```
