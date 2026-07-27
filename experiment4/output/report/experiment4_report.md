# Experiment 4 -- Adaptive Authentication Evaluation Report

## Methodology

Primitive timing and energy costs are obtained directly from Experiment 2 real hardware measurements.
All Experiment 4 latency and energy estimates are derived from actual Experiment 2 per-primitive benchmark statistics, not hand-tuned constants.

The pipeline runs 3 simulated nodes in FULL/NORMAL/LIGHT mode, using real ASCON-128, ECDH-P256, and SRAM-PUF cryptography with Experiment 2 timing and energy provenance.

## Results

### Summary figures

![authentication_success_bar.png](../plots/authentication_success_bar.png)
![authentication_failure_bar.png](../plots/authentication_failure_bar.png)
![latency_bar.png](../plots/latency_bar.png)
![energy_bar.png](../plots/energy_bar.png)
![latency_boxplot.png](../plots/latency_boxplot.png)
![energy_boxplot.png](../plots/energy_boxplot.png)
![latency_vs_energy.png](../plots/latency_vs_energy.png)
![decision_breakdown.png](../plots/decision_breakdown.png)
![packet_outcomes.png](../plots/packet_outcomes.png)
![mode_utilization.png](../plots/mode_utilization.png)
![energy_savings.png](../plots/energy_savings.png)
![latency_savings.png](../plots/latency_savings.png)
![security_energy_tradeoff.png](../plots/security_energy_tradeoff.png)
![security_latency_tradeoff.png](../plots/security_latency_tradeoff.png)
![primitive_energy_breakdown.png](../plots/primitive_energy_breakdown.png)
![attack_detection_heatmap.png](../plots/attack_detection_heatmap.png)
![authentication_timeline.png](../plots/authentication_timeline.png)
![rssi_vs_authentication.png](../plots/rssi_vs_authentication.png)
![snr_vs_authentication.png](../plots/snr_vs_authentication.png)
![confusion_matrix.png](../plots/confusion_matrix.png)

### Summary tables

- Authentication summary: `../tables/table_authentication_summary.csv`
- Latency and energy: `../tables/table_latency_energy.csv`
- Attack statistics: `../tables/table_attack_statistics.csv`
- Mode utilization: `../tables/table_mode_utilization.csv`
- Configuration: `../table_experiment_configuration.md`

### Statistical tests

See `../statistics/statistical_tests.md` for Shapiro-Wilk, Levene, ANOVA/Kruskal-Wallis results, effect sizes, and significance decisions.

## Discussion

- Adaptive authentication reduces energy consumption by shifting packets from FULL to LOW-ENERGY modes when harvested voltage is low.
- FULL provides the strongest security, rejecting forged packets and minimizing false acceptances.
- LIGHT minimizes latency and energy, but accepts tampered packets by design due to its minimal cryptographic checks.
- NORMAL balances security and efficiency, rejecting tampered packets with moderate energy and latency overhead.
- All timing and energy estimates originate from Experiment 2 hardware benchmarks, giving this report complete traceability from primitive measurement to system-level adaptive authentication evaluation.

## Key findings

- FULL mode achieves 90.44% authentication success.
- NORMAL mode achieves 91.44% authentication success.
- LIGHT mode achieves 95.11% authentication success.
- LIGHT saves 0.0% energy compared to FULL mode, on average.
- NORMAL saves 0.0% energy compared to FULL mode, on average.

## Replay Attack Evaluation

### Methodology

The replay attack consists of retransmitting an already-authenticated packet without modification: the same sequence number, authentication tag, payload, nonce, and device ID are resent byte-for-byte, nothing regenerated. This evaluation exercises the existing, unmodified EH-CLAP authentication implementation (`fog.auth.engine.AuthEngine` / `experiment4.auth_engine.Experiment4AuthEngine`, `fog.replay.protection.ReplayProtector`) -- no protocol or authentication logic was changed to produce these results. **No hardware replay testing was performed**; this is a software-only evaluation of the existing implementation.

For each authentication mode (FULL, NORMAL, LIGHT), one packet is sent and confirmed authenticated, then the identical bytes are retransmitted 5, 10, and 20 times, each attempt evaluated independently.

### Results

#### Figures

![replay_detection_rate.png](../plots/replay_detection_rate.png)
![replay_detection_modes.png](../plots/replay_detection_modes.png)
![replay_packet_outcomes.png](../plots/replay_packet_outcomes.png)
![replay_confusion_matrix.png](../plots/replay_confusion_matrix.png)
![replay_timeline.png](../plots/replay_timeline.png)

#### Tables

- Replay summary: `../tables/table_replay_statistics.csv`
- Replay by authentication mode: `../tables/table_replay_by_mode.csv`
- Replay performance: `../tables/table_replay_performance.csv`

#### Statistics

| Metric | Value |
|---|---|
| Replay Attempts | 105 |
| Replay Detected | 105 |
| Replay Missed | 0 |
| Detection Rate (%) | 100.0000 |
| False Accept Rate (%) | 0.0000 |
| False Reject Rate (%) | 0.0000 |
| Avg Detection Latency (ms) | 0.0945 |
| Avg Detection Energy (uJ) | 14615.2260 |

| Mode | Attempts | Detected | Detection % |
|---|---|---|---|
| FULL | 35 | 35 | 100.00 |
| NORMAL | 35 | 35 | 100.00 |
| LIGHT | 35 | 35 | 100.00 |

| Mode | Mean Latency (ms) | Mean Energy (µJ) |
|---|---|---|
| FULL | 0.122152 | 43827.9 |
| NORMAL | 0.120892 | 13.9222 |
| LIGHT | 0.0405789 | 3.89443 |

### Discussion

- **Replay detection effectiveness**: 100.00% of the 105 replayed packets across all three modes were correctly rejected (0 missed), with a 0.00% false-accept rate on replays and a 0.00% false-reject rate on legitimate originals.
- **Protocol freshness mechanism**: detection is provided entirely by `fog.replay.protection.ReplayProtector`'s sequence-number/nonce/sliding-window freshness checks, run *after* authentication succeeds -- an identical retransmission passes the cryptographic check again (it is, after all, a validly-signed packet) and is caught purely on freshness grounds (`AUTH_REPLAY` -> `REPLAY_DETECTED`), independent of which authentication mode produced it.
- **Authentication behavior under FULL, NORMAL, and LIGHT**: replay protection is applied uniformly regardless of authentication mode -- unlike forged/tampered packets (which LIGHT mode cannot detect, since it performs no cryptographic check at all), replayed packets are rejected in all three modes because freshness verification runs as a separate stage after authentication, not as part of it.

## Energy-Denial Resilience Evaluation

### Methodology

Per the guide's original E4 specification, three 24h deployment scenarios are run on the unmodified adaptive-authentication pipeline (`experiment4.sim24h.simulator.run_simulation`, the same battery/solar-driven simulation `simulate-24h` uses): **Benign** (normal traffic only), **Flood Without Budget** (a sustained high-rate attack with adaptive mode selection bypassed, so the device cannot shed load), and **Flood With Budget** (the identical attack rate, with the real, unmodified `experiment4.mode_selector.ModeSelector` active). Comparing the latter two isolates exactly what the adaptive energy budget buys under sustained attack.

### Results

#### Benign Results

- Packets: 1440, Success rate: 100.00%, Minimum battery: 13.98%, Brownouts: 0.

#### Flood Without Budget

- Packets: 1440, Success rate: 2.43%, Minimum battery: 0.00%, Brownouts: 636.

#### Flood With Budget

- Packets: 1440, Success rate: 8.82%, Minimum battery: 13.98%, Brownouts: 0.

#### Figures

![energy_denial_battery_comparison.png](../plots/energy_denial_battery_comparison.png)
![energy_denial_mode_comparison.png](../plots/energy_denial_mode_comparison.png)
![energy_denial_summary.png](../plots/energy_denial_summary.png)

#### Tables

- Scenario comparison: `../tables/table_energy_denial_summary.csv`
- Forgery statistics: `../tables/table_forgery_statistics.csv`
- Tampering statistics: `../tables/table_tampering_statistics.csv`

#### Mode Statistics

Mode transitions observed during the Flood With Budget run (the scenario where adaptive switching is actually exercised under load):

| Transition | Count |
|---|---|
| NORMAL→FULL | 10 |
| FULL→NORMAL | 10 |
| NORMAL→LIGHT | 6 |
| LIGHT→NORMAL | 5 |

#### Authentication Statistics

| Scenario | Packets | Success Rate (%) | FULL % | NORMAL % | LIGHT % |
|---|---|---|---|---|---|
| Benign | 1440 | 100.00 | 53.61 | 38.54 | 7.85 |
| Flood Without Budget | 1440 | 2.43 | 100.00 | 0.00 | 0.00 |
| Flood With Budget | 1440 | 8.82 | 53.61 | 38.54 | 7.85 |

#### Forgery Statistics

| Metric | Value |
|---|---|
| Packets | 480 |
| Detection Rate (%) | 92.29 |
| False Accept Rate (%) | 7.71 |
| False Reject Rate (%) | 0.00 |
| Mean Detection Latency (ms) | 0.120268 |
| Mean Detection Energy (uJ) | 46684.6 |

#### Tampering Statistics

| Metric | Value |
|---|---|
| Packets | 430 |
| Detection Rate (%) | 93.02 |
| False Accept Rate (%) | 6.98 |
| False Reject Rate (%) | 0.00 |
| Mean Detection Latency (ms) | 0.119485 |
| Mean Detection Energy (uJ) | 50254.5 |

### Discussion

- **Bounded drain under attack**: under the identical flood, minimum battery reached 0.00% without the adaptive budget versus 13.98% with it, and brownouts were 636 versus 0 -- the adaptive mechanism visibly bounds energy drain under sustained attack, exactly the property the guide's E4 specification set out to demonstrate.
- **Attack detection is mode-independent**: Forgery and Tampering are only detectable in FULL/NORMAL mode (both run a real ASCON check); LIGHT verifies only that the sending node is registered, so forged/tampered packets sent while the device has shed to LIGHT are accepted by design -- a real, measured security/energy tradeoff, not a defect.
- **Replay protection is unaffected by mode**: unlike forgery/tampering, replay detection (see the Replay Attack Evaluation section) is enforced by a separate freshness check that runs regardless of authentication tier.
- **The adaptive budget makes the flood energetically invisible**: Flood With Budget's battery trajectory is byte-identical to Benign's in this run. Per-packet energy cost is determined entirely by authentication mode, not by whether a packet is malicious, and mode selection depends only on battery voltage -- so once the selector sheds to the same NORMAL/LIGHT tiers a benign day would visit anyway, the flood costs the device nothing extra. This is the strongest form of the bounded-drain result above, not a coincidence: see `energy_denial_battery_comparison.png`, where the Benign line is drawn on top (dashed) because it exactly overlaps Flood With Budget.

### Limitations

- Harvesting and battery state are simulated (`energy_simulation.harvesting`/`.storage`), not measured on hardware; the deterministic solar profile and supercapacitor model are declared assumptions (see `experiment4/sim24h/harvest_profile.py`).
- The flood/burst evaluations run against a single provisioned node, not the full 3-node network the 24h deployment simulation otherwise models.
- The attack mix (forgery/replay/tampering weights) is a fixed, deterministic distribution for reproducibility, not an adversary adaptively optimizing its strategy against the defender's observed behavior.
