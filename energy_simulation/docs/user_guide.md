# User Guide

## Install

```bash
pip install -e ".[dev]"      # from the repo root; installs the `energysim` CLI
```

## Commands

```bash
energysim show-config                 # print the merged 6-file configuration
energysim harvest --timestep-s 300    # preview harvesting profile -> datasets/harvest_profile.csv
energysim simulate --duration-s 86400 --timestep-s 1 --num-nodes 10 --name day10
energysim analyze reports/day10/trace.csv
energysim report --name day10         # analytics + figures -> reports/day10/plots/
energysim scenario energy_denial      # a Phase E8 scenario end-to-end
energysim compare                     # lyapunov vs greedy vs threshold
```

Global options: `--config PATH`, and for simulation commands `--seed`,
`--duration-s`, `--timestep-s`, `--num-nodes`.

## Typical workflow

1. Edit `config/*.yaml` (or copy them and pass `--config`).
2. `energysim simulate --name run1` -> writes `reports/run1/trace.csv`,
   `trace.sqlite`, `node_metrics.{csv,json}`, `fleet_metrics.json`.
3. `energysim report --name run1` -> figures under `reports/run1/plots/`.
4. Inspect `fleet_metrics.json` for KPIs (delivery rate, auth success rate,
   lifetime, recharge cycles, energy utilization).

## Scenarios

`sunny_day`, `cloudy_day`, `night_only`, `low_battery`, `high_harvesting`,
`energy_denial`, `burst_traffic`, `continuous_sensing`, `mixed_workloads`.
Each writes to `reports/scenario_<name>/`.

## Reproducibility

Pass `--seed N` (or set `seed` in `simulation.yaml`). Same seed + same config
= identical trace.
