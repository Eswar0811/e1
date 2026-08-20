# E5 Audit Report

Audit method: repo-wide keyword search (see `E5_code_location.txt`), direct
inspection of source code, config files, checked-in datasets, and generated
output files. No claim below is taken from a README or markdown report
without being traced to an actual file on disk.

## 1. E5 implementation status

**E5 (as specifically described in this audit brief) = NOT EXECUTED.**

No code in this repository implements the exact combination described:
a 24-hour, 1,440-minute-slot, NASA-POWER-driven simulation with a Lyapunov
V-parameter swept over {0.010, 0.030, 0.075, 0.150, 0.300, 0.600}, three
baselines named Always-L3/Always-L1/Fixed-threshold, and RF-spoofing/
PUF-cloning/energy-manipulation attack injection. No output file anywhere
in the repo is named `energy_trace.csv`, `lyapunov_sweep.csv`,
`battery_trace.csv`, `baseline_comparison.csv`, or `attack_results.csv`,
and no `results_E5/` directory exists.

However, this is **not** a case of documentation-only vaporware either.
Real, substantial, *actually-executed* energy/authentication co-simulation
code and output does exist in this repo, under different names and in
different directories than the brief assumes:

- `energy_simulation/` — a real Lyapunov drift-plus-penalty engine
  (`Q(t)`, `V`) with Greedy and Threshold baseline strategies, run once
  and producing a genuine 86,400-row (24h @ 1s resolution) trace plus a
  real 3-way strategy comparison (`energy_simulation/reports/compare/
  strategy_comparison.json`).
- `experiment4/sim24h/` — a real "simulate-24h" pipeline with per-packet
  attack injection (Normal/Forgery/Replay/Tampering — not the three attack
  types named in this brief) and real generated logs with battery-brownout
  events.
- `experiment5/` — a real, different, already-executed study ("Anchor
  Stability vs Supply Voltage") that is this repo's actual Experiment 5,
  unrelated to Lyapunov/V/attacks.

None of these three is a fabrication — each has real generated data behind
it — but none of them is the specific "E5" this brief describes, and the
brief's specific numeric claims (Section 10 below) do not trace to any of
them.

## 2. Code locations

See `E5_code_location.txt` for the full itemized listing. Summary:

| Candidate | Directory | What it actually is |
|---|---|---|
| 1 | `energy_simulation/` | Generic Lyapunov/Greedy/Threshold energy-vs-auth-tier simulator |
| 2 | `experiment4/sim24h/` | 24h packet-level attack (Forgery/Replay/Tampering) + energy-denial simulator |
| 3 | `experiment5/` | Voltage-sweep PUF+RF anchor-stability study (this repo's real "Experiment 5") |

## 3. Input datasets

- `energy_simulation/datasets/harvest_profile.csv` — 1,440 rows, 60s
  resolution, 24h span. **This is a tool-generated preview** ("written by
  `energysim harvest`" per its own README), not a measured or NASA input.
- `energy_simulation/datasets/measured_irradiance.csv` — 144 rows, 600s
  resolution, 24h span. Its own README explicitly labels it a **sample**:
  "Replace it with your real solar-panel log; nothing else changes."
- **No NASA POWER data was found anywhere in the repository** (case-
  insensitive search for "nasa power"/"nasa_power": zero hits).

## 4. Output files found (real, verified to exist and contain real data)

```
energy_simulation/reports/default/
├── trace.csv            (14.3 MB, 86,401 rows incl. header)
├── trace.sqlite          (7.6 MB)
├── node_metrics.csv/json
├── fleet_metrics.json
└── plots/                (20 PNG/PDF/SVG figures, incl. node0_lyapunov_queue.png)

energy_simulation/reports/scenario_sunny_day/   (same structure, second run)
energy_simulation/reports/compare/strategy_comparison.json  (3-strategy comparison)

experiment4/output/report/energy_denial_logs/
├── benign_log.csv
├── flood_with_budget_log.csv
└── flood_without_budget_log.csv   (real per-packet attack/brownout logs)

experiment5/results/
├── measurements.csv, summary.csv, summary.{md,html,tex}, thresholds.json
├── node1/, plots/, raw/
```

None of these paths match the brief's expected tree
(`results_E5/{energy_trace,simulation_results,baseline_results,
lyapunov_sweep,battery_trace,utility_trace}.csv` + `figures/`).

## 5. Simulation duration / number of time slots

- `energy_simulation`: `duration_s: 86400.0` (24h), `timestep_s: 1.0` →
  **86,400 one-second slots** (confirmed by `trace.csv`'s 86,400 data
  rows, `t_s` running 0 → 86,399). **Not** 1,440 one-minute slots.
- `experiment4/sim24h`: also a 24h simulation, resolution not separately
  re-verified here beyond the log files' second-level timestamps (see
  `energy_denial_logs/*.csv`, `t_s` column in seconds).

## 6. Lyapunov parameters

- `Q(t)` (virtual energy-deficit queue) and `V` (drift-plus-penalty
  weight) are both real, implemented in
  `energy_simulation/optimization/lyapunov.py::LyapunovStrategy`.
- Configured value: **`v_parameter: 50.0`** (`energy_simulation/config/
  authentication.yaml`) — a single fixed value.
- **No V-sweep exists.** No code sweeps V over any list of values, and the
  specific brief-claimed sweep {0.010, 0.030, 0.075, 0.150, 0.300, 0.600}
  does not appear anywhere in the repo (grep for each value, zero
  matching context).

## 7. Baselines

Three strategies genuinely exist and were genuinely run and compared
(`energy_simulation/reports/compare/strategy_comparison.json`):

| Strategy (as implemented) | Brief's expected baseline | Match? |
|---|---|---|
| `greedy` — always the strongest tier the SoC policy allows | "Always-L3" | Conceptual overlap only; not literally "L1/L2/L3", tiers are CRITICAL/HIGH/NORMAL/LOW/MINIMAL |
| `threshold` — fixed SoC threshold | "Fixed threshold" | Closest real match |
| *(none)* | "Always-L1" | **Not implemented** — no strategy forces the weakest tier unconditionally |

Actual measured results from `strategy_comparison.json` (1 node, 24h):

| Strategy | Brownouts | Mean reserve SoC | Mean energy utilization |
|---|---|---|---|
| lyapunov | 2 | 0.528 | 0.981 |
| greedy | 2 | 0.533 | 0.979 |
| threshold | 0 | 0.581 | 0.964 |

## 8. Attack scenarios

Implemented (`experiment4/sim24h/attacks.py`): **Normal, Forgery, Replay,
Tampering** — real attacks exercised against the real ASCON/replay-
protection verification path, with real per-packet outcomes logged.

**Not implemented anywhere in the repo**: RF spoofing, PUF cloning, or
energy manipulation as named/modeled attack types. (Note: `experiment3`
does real RF-fingerprint classification, and `experiment1` does real
PUF BER analysis, but neither implements an adversarial "spoofing"/
"cloning" attack simulation against those systems.)

## 9. Verified vs. unverified results

| Claim | Traced to a real file? | Actual value found |
|---|---|---|
| 0 brownouts | **NO** | `strategy_comparison.json`: lyapunov=2, greedy=2, threshold=0 brownouts |
| Mean battery level 2.10 | **UNVERIFIED** (close-ish) | `trace.csv` `stored_energy_j` mean = **1.984 J** (different simulator/units than any "level" metric) |
| Minimum reserve 1.98 J | **NO** | `trace.csv` `stored_energy_j` min = **0.125 J** (the node's battery actually depletes to its floor and shuts down before 24h elapses) |
| Final reserve 2.36 J | **NO** | `trace.csv` `stored_energy_j` final value = **0.125 J** (ends in shutdown, not a healthy reserve) |
| V sweep utility 0.641 → 0.839 | **NO** | No utility metric by that name exists in any generated file; no V sweep was run at all |
| Battery reserve 2.059 J → 1.135 J (V sweep) | **NO** | Not found; no V sweep exists |
| RF spoofing: 0% success | **NO** | No RF-spoofing attack type is implemented anywhere |
| PUF cloning: 0% success | **NO** | No PUF-cloning attack type is implemented anywhere |
| Energy manipulation: 100% detected | **NO** | No energy-manipulation attack type is implemented anywhere |

**All nine specific numeric claims in the brief are unverified against
this repository's actual code and generated data; several are directly
contradicted by real generated output** (brownouts, minimum/final
reserve).

## 10. Missing components

- A V-parameter sweep script/config (over any value set, not just the
  brief's specific six).
- RF-spoofing, PUF-cloning, and energy-manipulation attack models.
- A literal "Always-L1" (always-weakest-tier) baseline strategy.
- A `results_E5/` (or equivalently named) output directory consolidating
  this specific simulation's artifacts.
- Any NASA POWER (or other named real-world) irradiance dataset — the
  checked-in profiles are explicitly self-labeled samples/previews.
- Traceability for all nine specific numeric claims audited in Section 9.

---

# FINAL RESPONSE

**E5 STATUS: NOT DONE**

*(as specifically described in this brief — see Section 1 for the nuance:
related, real, already-executed energy/authentication simulation code
exists under different names, but not this exact simulation.)*

**Evidence:**

- Code found: **YES** (partial/analogous — `energy_simulation/`,
  `experiment4/sim24h/`, `experiment5/`; none is an exact match to the
  brief's spec)
- Input data found: **YES, but not NASA POWER** — self-labeled sample/
  preview irradiance profiles only
- Simulation outputs found: **YES** (real `trace.csv`, `strategy_
  comparison.json`, energy-denial logs — but not in the brief's expected
  file names/locations, and not matching its claimed numbers)
- 24-hour trace found: **YES** (`energy_simulation`: 86,400 one-second
  slots; not the brief's 1,440 one-minute slots)
- Lyapunov sweep found: **NO** (Lyapunov engine exists and ran once at a
  single fixed V=50.0; no sweep)
- Attack evaluation found: **PARTIAL** (Forgery/Replay/Tampering attacks
  were really simulated in `experiment4/sim24h`; RF spoofing/PUF cloning/
  energy manipulation were not)

**Final conclusion:** E5, as specifically described in this brief, **cannot
be included in the EH-CLAP paper as-is** — none of its nine headline
numeric claims can be traced to generated data, and several are
contradicted by the real simulation output that does exist. The
*underlying capability* (a real Lyapunov energy-authentication
co-simulation with baseline comparison, and a real 24h attack simulation)
does exist in this repo and did run, so a genuine E5 result is achievable
here — but it would need to be built from what actually exists
(`energy_simulation` + `experiment4/sim24h`), with an actual V-sweep run,
actual RF-spoofing/PUF-cloning/energy-manipulation attack models added,
and a real irradiance dataset sourced, before any of the specific
numbers in this brief could be reported as real results.
