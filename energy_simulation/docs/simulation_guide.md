# Simulation Guide

## The loop

`SimulationEngine.run()` steps `n = round(duration_s / timestep_s)` times. At
each step, for every node:

1. the node's harvester produces a `HarvestSample` for `(t, dt)`;
2. `Node.step(sample, t, dt)` absorbs harvested energy, applies leakage and any
   energy-denial drain, updates the optimizer's virtual queue, gates on
   brown-out/recover, runs the duty cycle (sense -> authenticate -> transmit or
   sleep), and returns a `StepRecord`.

## Time resolution

`timestep_s` trades fidelity for cost. Rules of thumb:

- Set `timestep_s <= sense_interval_s` or sensing coincides with every step
  (no sleep is ever recorded).
- For 24 h at `timestep_s=1` you get 86 400 rows/node; at `timestep_s=60`,
  1 440 rows/node. Use coarse steps for scaling studies, fine steps for
  energy-trace fidelity.

## Scale

`num_nodes` supports 1, 3, 10, 50, 100 (and up to 1000). Nodes are independent;
memory is O(num_nodes x timesteps). Durations from minutes to multiple days are
just `duration_s`.

## Seeds

A single `simulation.seed` seeds a master `SeedSequence`; each node spawns two
independent child streams (node/traffic logic and harvester weather noise).
Same seed + same config = identical output, so results are reproducible and
diffable across runs.

## Energy-denial attack

Enable `energy_denial` in `simulation.yaml` (or run `energysim scenario
energy_denial`) to force `forced_rx_per_s` attacker-induced RX wake-ups during
`[start_s, start_s+duration_s)`, draining the node faster -- the framework's
model of the denial-of-energy threat.
