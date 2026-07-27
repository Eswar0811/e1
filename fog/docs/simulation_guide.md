# Simulation Guide

This covers `fog.testbed` — the Phase C multi-node software testbed — as
distinct from `fog.simulator`, the single-stream hardware-free source behind
`fog run`/`fog simulate` (see `fog/simulator/README.md` and
`fog/docs/architecture.md`'s "Moving from simulation to real hardware"
section for that one).

## Why a second simulator?

`fog.simulator.TrafficGenerator` answers "does the fog node correctly
authenticate and reject traffic from one paced stream?" `fog.testbed`
answers a different, network-level question: "what happens across many
independently-scheduled nodes, an unreliable channel, and adverse
conditions (attacks, congestion, energy exhaustion, reboots, random
failures) — and can I get a reproducible, publication-quality report out of
it automatically?"

## Pipeline

```
VirtualNode (x N, independent schedule/energy/liveness)
        |
TestbedPacketGenerator  -- picks a PacketKind per transmission (Strategy)
        |
ChannelModel             -- loss / delay / jitter / corruption / duplicate / reorder
        |
SimulationEngine          -- virtual-clock discrete-event loop (heapq)
        |
fog.core.processor.PacketProcessor   -- THE SAME real pipeline: parse ->
        |                                authenticate -> replay-check -> ACK -> log
        |
TestbedRepository (testbed_events)  -- ground truth + auth outcome, per delivery
        |
TestbedAnalytics -> ReportGenerator  -- CSV / Markdown / LaTeX / PNG / Excel / PDF
```

Nothing above the channel layer re-implements authentication or replay
detection — `SimulationEngine._handle_arrival` builds a `RawFrame` and calls
`PacketProcessor.process_frame()`, the exact same method the CLI's `fog run`
uses. This is deliberate: a testbed that scored its own reimplementation of
auth/replay logic would tell you nothing about whether the *real* pipeline
is correct.

## Virtual time — the one thing to understand before trusting long runs

`SimulationEngine` does not call `time.sleep()`. It advances a virtual clock
by popping the next-soonest event off a min-heap (`heapq`), so "run for 1
day" with 100 nodes finishes in however long Python takes to process the
resulting events (typically seconds to well under a minute — see
`TestbedConfig.max_events`, which caps runaway event counts and reports
`RunSummary.truncated=True` if hit).

The tradeoff: `fog.core.processor.PacketProcessor` evaluates timestamp drift
and replay-cache TTLs against the **real** wall clock (`time.time()`), which
barely advances during a fast simulated run. So:

- Packet-volume/throughput/loss/energy/congestion statistics are fully
  meaningful for any simulated duration, however long.
- Timestamp-drift rejection is only meaningfully exercised for packets
  explicitly backdated at generation time — `PacketKind.DELAYED`
  (`fog/testbed/packet_types.py::DelayedPacketStrategy`) subtracts its delay
  from the packet's own `timestamp` field before signing, so it looks stale
  to `AuthEngine.verifyTimestamp` immediately, regardless of how fast the
  engine actually executes.
- Nonce-cache TTL expiry (`nonce_cache_ttl_s`) and the periodic sweep
  interval essentially never fire during a fast run, since they depend on
  real elapsed seconds. Nonce/sequence/sliding-window *capacity*-based
  duplicate detection (the primary replay defense) is unaffected — it's
  timestamp-based expiry specifically that a fast run won't exercise.

## The ten scenarios

| Scenario | What it changes | What it exercises |
|---|---|---|
| `normal_operation` | Nothing (baseline) | PDR/latency/energy under default conditions |
| `replay_attack` | `packet_mix.replay` way up | Sliding window, nonce cache, sequence cache |
| `authentication_failure` | 20% of "normal" packets signed with a random key | HMAC tag check in isolation |
| `nonce_reuse` | 20% of "normal" packets reuse the node's last nonce (new seq/payload) | Nonce cache vs. sliding window (distinct from a byte-identical replay) |
| `packet_corruption` | `corrupted`/`tampered`/`malformed` way up, channel `corruption_probability` x8 | CRC integrity check + HMAC tag check |
| `node_reboot` | ~40% of nodes call `VirtualNode.reboot()` mid-run (sequence/nonce reset, key/energy survive) | Whether replay defenses still hold across a power-cycle |
| `high_traffic` | `packet_rate_hz` x5 | Throughput, queueing, processing latency |
| `low_energy` | Energy harvest well below transmit cost | Behavior as nodes run out of power mid-run |
| `congestion` | Node count >= 20, rate x3, loss/jitter/delay way up | A crowded gateway: loss + reordering + duplication together |
| `random_failures` | ~30% of nodes get an elevated per-node loss rate; ~30% randomly go down/up mid-run | Resilience to intermittent links, not just clean on/off |

Every scenario is a small `Scenario` subclass in `fog/testbed/scenarios.py`
(see that file's docstrings for the exact numbers) — adding an eleventh
means writing one more subclass and registering it in `SCENARIO_REGISTRY`.

## Adding a new attack scenario

1. Subclass `Scenario` in `fog/testbed/scenarios.py`.
2. Override `configure(base: TestbedConfig) -> TestbedConfig` to return a
   `base.model_copy(update={...})` with whatever channel/packet-mix/energy
   knobs your scenario needs.
3. Optionally override `apply_node_effects(nodes, rng)` (one-time mutation
   of the freshly built node population — e.g. giving some nodes a higher
   `loss_probability`) and/or `apply_engine_effects(engine, rng, duration_s)`
   (schedule lifecycle events via `engine.schedule_at(at, callback)` — e.g.
   a reboot or a down/up toggle at a specific virtual time).
4. Optionally override `modifiers(node, rng) -> dict[str, bool]` if your
   scenario needs to force `force_wrong_key`/`force_nonce_reuse` on a
   fraction of otherwise-normal transmissions.
5. Add the class to the tuple in `SCENARIO_REGISTRY` at the bottom of the
   file. `fog testbed list-scenarios` and `create_scenario()` pick it up
   automatically — no other file changes.

## Adding a new packet kind

1. Add a member to `PacketKind` (`fog/testbed/packet_types.py`).
2. Subclass `PacketGenerationStrategy`, implement `build(ctx) ->
   GeneratedPacket`, and set the `kind` and `ground_truth_attack`
   convention consistently with the existing ten (see the module docstring
   for the malicious-vs-benign labeling rule).
3. Register the instance in `build_strategy_registry()`.
4. Add a weight field to `PacketMixConfig` (`fog/config/schema.py`) and wire
   it into `_weights_from_mix()` (`fog/testbed/packet_generator.py`).

## Tying back to reports and the dashboard

Every field `TestbedAnalytics.summary_table()` exposes — PDR, auth success
rate, replay detection rate, detection precision/recall/F1/accuracy,
latency percentiles, packet-loss/kind/auth-result breakdowns — is what
`fog.testbed.reports.ReportGenerator` renders into every requested format,
and what the Streamlit dashboard's "Testbed Runs" tab reads back per run
(live, via the `JsonSnapshotObserver`-written `live_status.json` while a run
is in progress; from `testbed_events` once it's finished). Nothing computes
these numbers twice.
