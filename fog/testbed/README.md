# fog/testbed

The Phase C software testbed — a hardware-free, **multi-node** LoRa network
emulator. Where `fog.simulator` produces one paced stream of synthetic
traffic for the live `fog run`/`fog simulate` pipeline, this package
emulates the network *around* many independent nodes at once: a channel
model with loss/delay/jitter/corruption/duplication/reordering sits between
them and the same reused authentication/replay pipeline, driven by a
virtual-clock discrete-event engine so a multi-day scenario finishes in
seconds of real time.

- `node.py` — `VirtualNode`: per-node key, energy, sequence/nonce counters,
  transmission schedule, per-node loss probability, and `reboot()`/
  `set_down()`/`set_up()` for lifecycle scenarios.
- `packet_types.py` — the ten packet-generation strategies (Strategy
  pattern), one `PacketGenerationStrategy` subclass per `PacketKind`: normal,
  corrupted, tampered, replay, delayed, duplicate, oversized, empty, random,
  malformed.
- `packet_generator.py` — `TestbedPacketGenerator`: weighted selection among
  the ten strategies, driven by `testbed.yaml`'s `packet_mix` and a single
  shared, seeded `random.Random` for full reproducibility.
- `channel.py` — `ChannelModel`: probabilistic loss, delay, jitter,
  corruption, duplication, and out-of-order delivery, applied per
  transmission.
- `observer.py` — the Observer pattern: `EventBus` + `SimulationObserver`
  implementations (`StatsObserver`, `LoggingObserver`, `JsonSnapshotObserver`
  — the last one is what the Streamlit dashboard's live-run view polls).
- `factory.py` — `NodeFactory` (Factory pattern): builds the node population
  and a matching `KeyStore` from deterministic per-node keys, so a run can
  scale to 100 nodes without 100 manual `authentication.yaml` entries.
- `engine.py` — `SimulationEngine`: the virtual-clock discrete-event loop.
  Every delivered frame is fed through the *real*
  `fog.core.processor.PacketProcessor` — this module only decides *when*
  nodes transmit and what the channel does, never re-implementing
  authentication or replay-detection.
- `scenarios.py` — `Scenario` (ten concrete subclasses) + `create_scenario`
  factory + `ScenarioRunner`, the orchestrator `fog testbed run` drives:
  build nodes → run the engine → analyze → auto-generate every requested
  report format.
- `analytics.py` — `TestbedAnalytics`: PDR, auth success rate, replay
  detection rate, precision/recall/F1/accuracy, latency percentiles,
  packet-loss/kind/auth-result breakdowns, per-node activity, energy
  timeline, traffic-over-time, histograms, and CDFs — all derived from one
  run's persisted event log.
- `reports.py` — `ReportGenerator`: CSV, Markdown, LaTeX tables, PNG charts,
  an Excel workbook, and a combined PDF summary for every run.

## The ten scenarios

`normal_operation`, `replay_attack`, `authentication_failure`,
`nonce_reuse`, `packet_corruption`, `node_reboot`, `high_traffic`,
`low_energy`, `congestion`, `random_failures` — see `fog/docs/simulation_guide.md`
for what each one changes and why.

## Example

```python
from fog.config.loader import load_full_config
from fog.testbed.scenarios import ScenarioRunner

config = load_full_config()
result = ScenarioRunner(config).run("replay_attack", node_count=10, duration_s=300.0, seed=42)
print(result.summary)                  # RunSummary: sent/delivered/dropped/auth_success/...
print(result.analytics_summary)        # PDR, detection precision/recall/F1, ...
print(result.report_paths.all_paths()) # every CSV/MD/LaTeX/PNG/XLSX/PDF file written
```

Or from the CLI:

```bash
fog testbed list-scenarios
fog testbed run replay_attack --nodes 10 --duration 5m --seed 42
fog testbed runs
fog testbed report <run_id> --formats markdown,pdf
```

## Design notes worth knowing before extending this package

- **Virtual time, not wall time.** `SimulationEngine` advances a min-heap of
  scheduled events, not `time.sleep()` — a "1 day" scenario completes in
  however long the events take to process. Because of this, authentication
  timestamp-drift is only meaningfully testable for packets that are
  deliberately backdated at generation time (`DelayedPacketStrategy`), not
  via elapsed wall-clock time — `fog.core.processor.PacketProcessor`
  evaluates `now` with the real clock, and a fast simulated run barely moves
  it. See `fog/docs/simulation_guide.md`.
- **Ground truth conventions.** `ground_truth_attack` is set only for
  packets a correct pipeline *should* reject (corrupted, tampered, replay,
  malformed, random, plus the nonce-reuse/wrong-key modifiers on an
  otherwise normal packet). Structurally unusual but non-malicious kinds
  (empty, oversized, delayed, duplicate) leave it `None` — mixing them into
  detection-accuracy scoring would understate precision/recall on real
  attacks.
- **A duplicate delivery adds a row, not a transmission.** `testbed_events`
  rows with `duplicate=True` share the same `(node_id, sent_at)` as the
  original — `TestbedAnalytics` treats `~duplicate` as "one row per real
  transmission attempt" for delivery-ratio math.
- **The per-run packets DB is in-memory.** `ScenarioRunner` points the
  reused `PacketProcessor`'s `PacketRepository` at SQLite's `:memory:` —
  the real auth/replay/ACK/logging pipeline still runs for every packet,
  only its on-disk persistence is skipped, since `TestbedAnalytics` is built
  entirely from `testbed_events`, not the `packets` table.
- **Adding an eleventh scenario or packet kind requires touching exactly one
  file each** — a new `Scenario` subclass registered in `SCENARIO_REGISTRY`
  (`scenarios.py`), or a new `PacketGenerationStrategy` registered in
  `build_strategy_registry()` (`packet_types.py`). Nothing else needs to
  change, mirroring this codebase's existing "one switch point" convention
  (`fog.io.factory.create_packet_source`, `fog.auth.keystore.build_key_store`).

## Tests

`fog/tests/test_testbed_*.py` — one file per module above, plus
`test_testbed_cli.py` (the `fog testbed ...` commands) and
`test_testbed_migrations.py` / `test_testbed_repository.py` for the
persistence layer.
