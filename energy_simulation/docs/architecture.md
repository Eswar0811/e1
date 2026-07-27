# Architecture Guide

## The pipeline

```
Solar Irradiance -> Energy Harvester -> Power Mgmt + Storage -> Available Energy
   -> Adaptive Auth Policy -> Packet Scheduler -> Node State Machine
   -> Energy Consumption -> Lyapunov Optimizer -> Analytics -> Visualization
```

Each stage is a module that consumes the previous stage's output type and is
independently executable. The stage boundary types live in
`energy_simulation.core.models` (`HarvestSample`, `Packet`, `StepRecord`,
`NodeResult`), so stages are decoupled from one another's internals.

## Layering

| Layer | Packages | Depends on |
|-------|----------|------------|
| Config | `config` | -- |
| Boundary types | `core` | config |
| Physics models | `harvesting`, `storage` | core, config |
| Node behavior | `node`, `scheduler`, `authentication`, `optimization` | physics, core |
| Orchestration | `simulator` | node behavior |
| Post-processing | `analytics`, `visualization` | simulator, core |
| Surface | `app`, `experiments`, `scripts` | everything |

Dependencies point strictly downward; there are no cycles.

## Why this shape

The design's single organizing principle is **isolating the
hardware-migration surface**. Only three modules touch calibratable physics:

- `harvesting` -- the irradiance profile (a measured CSV replaces a synthetic
  curve behind the same panel model);
- `storage` -- capacitance/ESR/leakage or battery capacity/efficiency;
- `node/consumption` -- per-operation energy costs.

All three are entirely config-driven. Every other module -- the state machine,
policy, optimizer, engine, analytics, visualization -- operates on the
`StepRecord`/`NodeResult` types and never sees a physics constant. So moving
from simulation to hardware is a data/config swap at three well-marked seams,
never a code change to the processing pipeline. This mirrors the same property
in the sibling `puf_simulation` (swap `SRAMImage` source) and `fog` packages.

## Determinism

The engine derives an independent `numpy.random.SeedSequence` child stream per
node (and a separate one for harvester weather noise) from a single master
seed, so any run is exactly reproducible and nodes remain statistically
independent.
