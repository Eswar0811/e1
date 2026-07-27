# energy_simulation/analytics (Phase E9)

Turns a `SimulationResult` into KPIs and exportable tables.

- `metrics.py` -- `AnalyticsEngine`:
  - `records_dataframe()` -- the full per-timestep, per-node trace (tidy).
  - `node_metrics()` / `node_metrics_dataframe()` -- per-node KPIs: harvested/
    consumed/remaining energy, auth success rate (+Wilson CI), packet delivery
    rate, mean/p95 latency, sleep fraction, mean/min SoC, lifetime, recharge
    cycles, brownouts, energy-utilization efficiency.
  - `fleet_metrics()` -- fleet-wide aggregates.
- `export.py` -- `export_csv/json/sqlite` and `export_simulation()` (writes
  trace + node metrics + fleet metrics in every format).

## Example

```python
from energy_simulation.analytics.metrics import AnalyticsEngine
eng = AnalyticsEngine(result)
print(eng.fleet_metrics())
```
