# energy_simulation/config

The single source of truth for every tunable parameter. Nothing else in the
package hardcodes a physics constant, energy cost, or threshold -- it comes
from one of the six YAML files here, validated into a strict pydantic model.

- `schema.py` -- pydantic `_StrictModel` schemas (`extra="forbid"`) for all
  six files, plus the shared enums (`HarvestModel`, `StorageKind`,
  `AuthLevel`, `OptimizerStrategy`). Unknown or misspelled YAML keys fail
  loudly at load time.
- `loader.py` -- parses + validates each file and bundles them into an
  `EnergyConfig` dataclass via `load_full_config()`. `resolve_path()` makes
  config-relative paths absolute against the repo root.

## Files

| File | Phase | Model |
|------|-------|-------|
| `config.yaml` | -- | `AppConfig` |
| `harvesting.yaml` | E1 | `HarvestingConfig` |
| `battery.yaml` | E2 | `BatteryConfig` |
| `authentication.yaml` | E5/E6 | `AuthenticationConfig` |
| `simulation.yaml` | E3/E4/E7 | `SimulationConfig` |
| `plots.yaml` | E10 | `PlotsConfig` |

## Example

```python
from energy_simulation.config.loader import load_full_config
cfg = load_full_config()                 # loads config.yaml + the 5 it references
cfg = load_full_config("path/to/config.yaml")   # or a custom top-level file
```

Overrides are done immutably with pydantic `model_copy(update={...})`; see
`energy_simulation/experiments/scenarios.py` for the pattern.
