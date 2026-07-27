# energy_simulation/experiments (Phase E8)

Predefined experiment scenarios. Each is a pure function that returns a new
`EnergyConfig` with the relevant sections overridden (originals untouched).

- `scenarios.py` -- the `SCENARIOS` registry and `apply_scenario(name, cfg)`:
  `sunny_day`, `cloudy_day`, `night_only`, `low_battery`, `high_harvesting`,
  `energy_denial`, `burst_traffic`, `continuous_sensing`, `mixed_workloads`.

Each scenario runs end-to-end (and auto-generates reports) via the CLI.

## Example

```bash
energysim scenario energy_denial --num-nodes 5
energysim scenario cloudy_day
```
