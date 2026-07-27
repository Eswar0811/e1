# User Guide

Everything here assumes the environment is already set up per the top-level
[`README.md`](../../README.md)'s Quickstart (`.venv`, `pip install -e ".[dev]"`).
Every command below can also be run as `.venv/bin/python -m fog.app.cli ...`
if the `fog` console script isn't on your `PATH`.

## The live pipeline (`fog run` / `fog simulate`)

```bash
fog simulate --duration-s 30          # force the simulation source, run 30s
fog run                               # drive whatever config.yaml's source.type selects
fog stats                             # summary + per-node table + detection accuracy
fog plots                             # render charts to fog/data/plots/*.png
fog export --format csv               # dump the packets table to CSV (or --format json)
fog dashboard                         # launch the Streamlit dashboard
fog show-config                       # print the fully resolved configuration
```

`fog stats`/`fog plots`/`fog export` all read `database.yaml`'s `path` —
whatever source produced the data (simulated, a captured session, or real
hardware) is irrelevant to these commands.

## The testbed (`fog testbed ...`)

```bash
fog testbed list-scenarios
```
```
normal_operation        Default channel + packet mix; establishes the baseline PDR/latency/energy profile.
replay_attack           Elevated replay-packet ratio; scores the sliding window / nonce / sequence caches.
authentication_failure  Packets periodically signed with the wrong key; scores the HMAC tag check in isolation.
nonce_reuse             Packets periodically reuse a previous nonce with a fresh sequence/payload; scores the nonce cache.
packet_corruption       Elevated corrupted/tampered/malformed traffic plus a noisier channel; scores CRC + tag checks.
node_reboot             Random nodes reboot mid-run (sequence/nonce state resets); tests replay defenses across a reboot.
high_traffic            5x packet rate per node; stresses throughput, queueing, and processing latency.
low_energy              Energy budget deliberately unsustainable; tests behavior as nodes run out of power mid-run.
congestion              Increased node density, traffic rate, and channel loss/jitter together — a crowded gateway.
random_failures         Nodes randomly go down/up and some links get a persistently higher loss rate.
```

Run one:

```bash
fog testbed run replay_attack --nodes 10 --duration 5m --seed 42
```

```
running scenario='replay_attack' nodes=10
run replay_attack_1784560000_ab12cd34 finished sent=... delivered=... dropped=...
auth_success=... auth_fail=... replay_detected=... wall_clock_s=... truncated=False
PDR=0.94  auth_success_rate=0.81  detection_f1=0.93
reports written to fog/data/testbed_runs/replay_attack_1784560000_ab12cd34
  fog/data/testbed_runs/.../events.csv
  fog/data/testbed_runs/.../node_activity.csv
  fog/data/testbed_runs/.../plots/*.png            (8 charts)
  fog/data/testbed_runs/.../report.xlsx
  fog/data/testbed_runs/.../report.md
  fog/data/testbed_runs/.../report.tex
  fog/data/testbed_runs/.../report.pdf
```

`--duration` accepts `30s`, `5m`, `2h`, `1d`, or a bare number of seconds.
`--nodes` supports anything from 1 to 100+; `--seed` makes the run
byte-for-byte reproducible; `--formats csv,markdown` restricts which report
artifacts get generated (default: everything `testbed.yaml`'s
`report_formats` lists); `--max-events` raises the safety cap on very large
`node_count x duration` sweeps (see `fog/docs/simulation_guide.md`'s virtual-time
section for why this matters and what `truncated=True` means).

List past runs and regenerate a report without re-simulating:

```bash
fog testbed runs
fog testbed report replay_attack_1784560000_ab12cd34 --formats pdf
```

## The dashboard

```bash
fog dashboard
```

Opens a two-tab Streamlit app:

- **Live Pipeline** — the existing packet-database view (summary metrics,
  detection accuracy, six charts, per-node table, recent packets, CSV/JSON
  export buttons), auto-refreshing on the interval `dashboard.
  refresh_interval_s` sets.
- **Testbed Runs** — pick any past (or currently running) testbed run from
  a dropdown; see its live status (while in progress, via the snapshot
  `JsonSnapshotObserver` keeps updated), PDR/auth-success/replay-detection/F1
  headline metrics, every chart, the per-node activity table, and the most
  recent events.

## Replaying a captured or sample session

```bash
python -m fog.scripts.capture_session          # capture 10s of simulated traffic
python -m fog.scripts.generate_sample_files     # write small bin/json/csv samples
python -m fog.scripts.generate_testbed_samples  # write labeled testbed packet-kind samples
```

Then point `config.yaml` at whichever file you want to replay:

```yaml
source:
  type: replay
  params:
    path: fog/data/samples/testbed/packet_kinds_capture.jsonl
    speed_factor: 1000.0   # play back faster than real time
    loop: false
```

`fog run` will then drive the exact same pipeline as always against that
captured/labeled data — useful for regression-testing a specific set of
tricky frames (one of each packet kind, in the testbed sample's case)
without re-running a full simulation.

## Moving to real hardware

See the top-level [`README.md`](../../README.md) and
[`architecture.md`](architecture.md)'s "Moving from simulation to real
hardware" section — it's a two-line change to `config.yaml`'s `source`
block (and optionally `authentication.yaml`'s `key_provider`), nothing else.
