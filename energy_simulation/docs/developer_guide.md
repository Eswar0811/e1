# Developer Guide

## Setup

```bash
pip install -e ".[dev]"
pytest energy_simulation/tests -q
ruff check energy_simulation && black --check energy_simulation && mypy
```

Conventions (shared with `puf_simulation`/`fog`): PEP 8, line length 120,
strict typing, Black formatting, Ruff (`E,F,I,UP`), mypy with the pydantic
plugin. Config is pydantic `_StrictModel` (extra=forbid); data objects are
`@dataclass(slots=True)`; energy in J, power in W, time in s.

## Extension points

Every physics/behavior axis is a small interface with a factory, so you add a
variant without touching the simulator.

### A new harvesting model (E1)
Subclass `_BaseHarvester` and implement `irradiance_w_m2(t_s)`; the base
handles the panel/temperature model and weather. Add a `HarvestModel` enum
value and a branch in `create_harvester`. (The base already gives you cloud +
weather-noise + temperature derating for free.)

### A new storage device (E2)
Implement the `StorageDevice` protocol (`energy_j`, `usable_energy_j`,
`capacity_j`, `soc`, `voltage_v`, `absorb`, `deliver`, `apply_leakage`). Add a
`StorageKind` value and a branch in `create_storage`. Nothing above the storage
layer changes.

### A new optimizer strategy (E6)
Implement `OptimizationStrategy` (`update_queue`, `decide`). Add an
`OptimizerStrategy` value and a branch in `create_optimizer`. Compare it with
`energysim compare`, which iterates every enum value.

### A new scenario (E8)
Write `fn(cfg) -> cfg` returning a `model_copy`-updated config and add a
`Scenario` to the `SCENARIOS` registry. It becomes available to `energysim
scenario <name>` immediately.

### A new figure (E10)
Add a `plot_*(data, path_stem, config) -> list[Path]` using `_figure()` /
`save_figure()` and the `palette` roles, then wire it into
`save_all_node_plots` / `save_all_fleet_plots`.

### A new metric (E9)
Add a field to `NodeMetrics` and populate it in `compute_node_metrics`; it
flows into `node_metrics_dataframe()` and the exports automatically.

## Testing philosophy

Each module has a focused test file; the engine/node have integration tests
(determinism, brown-out, recovery, energy-denial). Aim to keep coverage >=95%.
New calibratable parameters should be exercised at both extremes.

## Adding a config field

1. Add it to the relevant `_StrictModel` in `config/schema.py` (with a default
   and validation).
2. Set it in the corresponding `config/*.yaml`.
3. Read it where needed -- never hardcode.
4. Add a validation test in `tests/test_config.py`.
