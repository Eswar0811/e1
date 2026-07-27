# energy_simulation -- Energy Harvesting & Adaptive Authentication Framework (Phase E)

Part of **EH-CLAP v3** (Energy Harvesting Cross-Layer Authentication
Protocol). The energy-harvesting IoT hardware is not available yet. This
package reproduces the energy behavior of an EH-powered node -- solar
harvesting, supercapacitor/battery storage, per-operation consumption, a
duty-cycled node lifecycle, an adaptive authentication policy, and a
Lyapunov drift-plus-penalty optimizer -- so the adaptive authentication
algorithm can be validated, statistically characterized, and
integration-tested today, then pointed at real measurements later with **no
change to the processing pipeline**, only to where the input data comes from.

It is the energy half of EH-CLAP v3's hardware-free simulation story,
alongside the device-side [`puf_simulation/`](../puf_simulation/) (SRAM PUF,
Phase D) and the laptop-side [`fog/`](../fog/) (fog node + network testbed,
Phase C) packages, whose conventions it mirrors (strict pydantic configs,
`slots=True` dataclasses, Typer+Rich CLI, Agg 300-DPI figures, CSV/JSON/SQLite
export).

## Architecture

```
Solar Irradiance          (energy_simulation.harvesting.models)   <-- swap this for measured panel data
        |
Energy Harvester          harvested power / energy / efficiency
        |
Power Management + Storage (energy_simulation.storage.models)      [supercapacitor | battery, common iface]
        |
Available Energy          state-of-charge, terminal voltage
        |
Adaptive Auth Policy      (energy_simulation.authentication.policy) [CRITICAL..MINIMAL tiers]
        |
Packet Scheduler          (energy_simulation.scheduler.scheduler)   [priority queue + traffic gen]
        |
Node State Machine        (energy_simulation.node.state_machine)    [BOOT..SHUTDOWN lifecycle]
        |
Energy Consumption        (energy_simulation.node.consumption)      [per-operation accounting]
        |
Lyapunov Optimizer        (energy_simulation.optimization.lyapunov) [pluggable strategies]
        |
Simulation Engine         (energy_simulation.simulator.engine)      [1..1000 nodes, deterministic]
        |
Analytics / Statistics    (energy_simulation.analytics.metrics)     [KPIs -> CSV/JSON/SQLite]
        |
Visualization             (energy_simulation.visualization.plots)   [publication-quality figures]
```

Each stage is independently executable and consumes the previous stage's
output type; the boundary types live in
[`energy_simulation.core.models`](core/models.py).

## Phase map

| Phase | What | Where |
|-------|------|-------|
| E1 | Solar harvesting models | [`harvesting/`](harvesting/) |
| E2 | Storage (supercap/battery) | [`storage/`](storage/) |
| E3 | Node consumption model | [`node/consumption.py`](node/consumption.py) |
| E4 | Node state machine | [`node/state_machine.py`](node/state_machine.py) |
| E5 | Adaptive authentication policy | [`authentication/`](authentication/) |
| E6 | Lyapunov optimizer (pluggable) | [`optimization/`](optimization/) |
| E7 | Multi-node simulation engine | [`simulator/`](simulator/) |
| E8 | Experiment scenarios | [`experiments/`](experiments/) |
| E9 | Analytics + export | [`analytics/`](analytics/) |
| E10 | Publication-quality figures | [`visualization/`](visualization/) |
| E11 | CLI | [`app/cli.py`](app/cli.py) |
| E12 | Unit tests (97% coverage) | [`tests/`](tests/) |
| E13 | Documentation | [`docs/`](docs/) |

## Installation

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"          # from the repo root (installs the `energysim` CLI)
```

Requires Python 3.12+. Runtime deps: numpy, scipy, pandas, matplotlib,
pydantic v2, pyyaml, rich, typer.

## Usage

### CLI (`energysim`)

```bash
energysim show-config                       # print the merged 6-file configuration
energysim harvest --timestep-s 300          # preview the harvesting profile -> datasets/
energysim simulate --duration-s 86400 --num-nodes 10 --name day10
energysim analyze energy_simulation/reports/day10/trace.csv
energysim report --name day10               # full analytics + figure suite -> reports/day10/plots/
energysim scenario energy_denial            # run a Phase E8 scenario end-to-end
energysim compare                           # lyapunov vs greedy vs threshold on one workload
```

All commands accept `--config PATH` and reproducible `--seed`.

### Python API

```python
from energy_simulation.config.loader import load_full_config
from energy_simulation.simulator.engine import SimulationEngine
from energy_simulation.analytics.metrics import AnalyticsEngine

cfg = load_full_config()
result = SimulationEngine(cfg).run()
engine = AnalyticsEngine(result)
print(engine.fleet_metrics())
df = engine.records_dataframe()             # tidy per-timestep, per-node trace
```

### One-shot demo

```bash
python -m energy_simulation.scripts.full_pipeline_demo
```

## Configuration

Every tunable parameter lives in one of six YAML files under
[`config/`](config/); nothing in the codebase is hardcoded. See the
[Configuration Guide](docs/configuration_guide.md).

| File | Phase | Contents |
|------|-------|----------|
| `config.yaml` | -- | project name, seed, paths to the other five files |
| `harvesting.yaml` | E1 | model, panel area/efficiency, irradiance, cloud, weather |
| `battery.yaml` | E2 | supercapacitor + battery parameters, storage kind |
| `authentication.yaml` | E5/E6 | per-tier costs, SoC thresholds, Lyapunov V/target |
| `simulation.yaml` | E3/E4/E7 | operation energy costs, node timing, traffic, engine |
| `plots.yaml` | E10 | DPI (>=300), formats (png/svg/pdf), figure size |

## Testing

```bash
pytest energy_simulation/tests -q                 # 100+ unit/integration tests
pytest energy_simulation/tests --cov=energy_simulation --cov-report=term-missing
ruff check energy_simulation && mypy && black --check energy_simulation
```

## From simulation to hardware

The pipeline is deliberately data-source agnostic. When hardware becomes
available, the **only** work is at the two input boundaries -- no change to
the simulation engine, adaptive policy, optimizer interface, analytics,
reporting, or visualization:

1. **Replace simulated harvesting with measured solar data.** Set
   `harvesting.model: measured` and point `irradiance_csv_path` at your
   panel's `time_s,irradiance_w_m2` log. `MeasuredHarvester` interpolates it
   through the *same* panel model, so every downstream `HarvestSample` is
   produced identically.
2. **Replace storage parameters with measured INA219 data.** Put the
   measured capacitance/ESR/leakage (or battery capacity/efficiency/cutoff)
   into `battery.yaml`. The `StorageDevice` interface is unchanged.
3. **Replace operation energy costs with measured figures.** Put measured
   INA219 per-operation energies (MCU active/sleep, LoRa TX/RX, SRAM-PUF,
   ASCON, sensor) into `simulation.yaml`'s `operations:` block.
4. **Validate the adaptive policy against firmware** by comparing the
   simulated authentication-tier decisions to the node's, and
5. **Compare simulated energy traces with real measurements** using the
   *same* `analytics` + `visualization` pipeline to produce the paper's E4
   figures.

Because harvesting, storage, and consumption are the only calibration
surfaces and each is fully config-driven, the transition is a data/config
swap, not a code change.
