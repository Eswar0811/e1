# Phase H — Live RF-Aware Authentication

Integrates the trained RF fingerprint CNN (**Phase G**, `experiment3`) into
the live EH-CLAP authentication pipeline so every received LoRa packet is
authenticated using both protocol information (**Phase A-C**, `fog`) and RF
physical-layer identity. Nothing in Phase A-G is modified — this layer only
composes those existing, already-tested interfaces:

* `fog.core.bootstrap.build_stack` / `fog.core.processor.PacketProcessor` —
  packet reception, parsing, HMAC device-ID verification, protocol-level
  replay protection, ACK generation, DB persistence, structured logging.
  Used exactly as-is; this layer hooks its `on_event` callback.
* `rf_pipeline.io` (`IQSource` + synthetic/file/directory/SigMF/RTL-SDR
  sources) — transport-agnostic RF capture.
* `ehclap_rf_original.rf_preprocess` — the *exact* burst-detection +
  spectrogram code that produced the real captured-IQ training data.
* `experiment3.infer` / `experiment3.confidence` — the trained CNN
  (`experiment3/runs/checkpoints/best_model.pt`) and Cφ confidence score.

## Architecture

```
Incoming LoRa Packet
        |
Packet Parsing + Device ID Verification     (fog.parser, fog.auth -- unmodified,
        |                                     inside fog.core.processor.PacketProcessor)
        |
RF IQ Capture (RTL-SDR / synthetic today)    (rf_pipeline.io.IQSource)
        |
Packet/Burst Extraction + Spectrogram        (ehclap_rf_original.rf_preprocess)
        |
CNN Inference -> RF Confidence (Cφ)          (experiment3.infer / .confidence,
        |                                     wrapped by authentication.rf_authenticator)
Energy Context                               (authentication.energy_monitor)
        |
Authentication Decision                      (authentication.authentication_engine,
        |                                     fusing protocol + RF + energy + replay)
        |
CSV Logging                                  (authentication.decision_logger)
```

### Authentication sequence (one packet)

1. `fog` receives + parses the frame and runs HMAC device-ID verification +
   protocol-level replay protection (nonce/sequence/sliding-window),
   producing a `ProcessingOutcome` — unmodified Phase A-C code.
2. `receiver.live_receiver.LiveReceiver._on_fog_event` fires with that
   outcome (the extension point `PacketProcessor` was already built with).
3. `authentication.replay_detector.ReplayDetector` adds a second, coarser
   check: duplicate packet ID / repeated timestamp, independent of step 1.
4. If protocol auth succeeded (or `always_run_rf_capture: true`),
   `authentication.rf_authenticator.RFAuthenticator` captures IQ, detects
   the burst, renders its spectrogram, and runs the CNN, returning the
   predicted node + Cφ + per-stage latency.
5. `authentication.energy_monitor.EnergyMonitor` reads the current
   voltage/current/power.
6. `authentication.authentication_engine.AuthenticationEngine` fuses all of
   the above into one accept/reject decision, using the confidence
   threshold for the active mode (resolved adaptively from the energy
   reading when `authentication_mode: adaptive`).
7. `authentication.decision_logger.DecisionLogger` appends one CSV row.
8. `authentication.statistics.AuthenticationStatistics` / `dashboard/live_dashboard.py`
   read that CSV for aggregate stats and live visualization.

## Layout

| Path | Phase | Responsibility |
|---|---|---|
| `authentication/config.py` | H10 | Pydantic schema + loader for `configs/authentication.yaml` |
| `authentication/rf_authenticator.py` | H1 | IQ capture -> burst detection -> spectrogram -> CNN inference -> Cφ + latency |
| `authentication/energy_monitor.py` | — | Live voltage/current/power reading (simulated today; INA219 stub, same "swap one file" convention as `fog.io.serial_source`/`rf_pipeline.io.rtlsdr_source`) |
| `authentication/authentication_engine.py` | H2/H5 | Fuses protocol auth + RF confidence + energy + replay into one decision, with per-mode confidence thresholds |
| `authentication/replay_detector.py` | H8 | Coarse packet-id/timestamp dedup, complementing `fog.replay.protection.ReplayProtector` |
| `authentication/decision_logger.py` | H4 | CSV logging of every decision |
| `authentication/statistics.py` | H7 | Accept/reject rates, per-device stats, False Accept/Reject Rate (when ground truth is available) |
| `receiver/live_receiver.py` | H3/H6 | Orchestrates `fog`'s `PacketProcessor` + the RF/energy/decision layer above, with full latency breakdown |
| `receiver/cli.py` | — | `ehclap-auth run` / `stats` / `dashboard` / `show-config` |
| `dashboard/live_dashboard.py` | H9 | Standalone Streamlit dashboard over the decision log |
| `configs/authentication.yaml` | H10 | All Phase H tunables |
| `tests/` | H11 | Unit tests per module + integration tests (simulation mode, replayed IQ, offline evaluation) |

## Configuration guide (`configs/authentication.yaml`)

| Field | Meaning |
|---|---|
| `authentication_mode` | `high_security` \| `normal` \| `low_energy` \| `adaptive` (default). `adaptive` resolves to `normal`/`low_energy` per packet from the live voltage vs. `energy.energy_threshold`. |
| `confidence_threshold.{high_security,normal,low_energy}` | Cφ acceptance bar per mode (0.98 / 0.95 / 0.90 by default). |
| `model.model_path` | Trained checkpoint (Phase G format: `model_state_dict` + `class_to_idx` + `config`). |
| `model.device` | `auto` \| `cpu` \| `cuda` \| `mps`. |
| `model.keep_spectrograms` / `model.scratch_dir` | Whether to retain generated spectrogram PNGs for audit (off by default — one PNG per packet otherwise accumulates). |
| `rf_capture.source_type` | `synthetic` (works today) \| `file` \| `directory` \| `sigmf` \| `rtlsdr` (hardware stub — see Troubleshooting). |
| `rf_capture.rtl_sdr_sample_rate` / `capture_duration` / `gain` / `center_freq_hz` / `device_index` | RTL-SDR capture parameters. |
| `burst_detection.*` | Passed straight to `ehclap_rf_original.rf_preprocess.detect_bursts`. |
| `spectrogram.*` | Passed straight to `ehclap_rf_original.rf_preprocess.stft_image`. |
| `energy.monitor_type` | `simulated` (works today) \| `ina219` (hardware stub). |
| `energy.energy_threshold` | Voltage below which `adaptive` mode switches to `low_energy`. |
| `energy.min_voltage_v` | Hard floor: readings below this reject outright regardless of mode. |
| `replay.timeout_s` / `replay.max_entries` | `ReplayDetector` cache sizing. |
| `node_mapping.node_id_to_rf_class` | LoRa `node_id` -> RF-fingerprint class name (must match `experiment3/configs/train.yaml`'s `class_names`). |
| `always_run_rf_capture` | Run RF capture even for packets that already failed protocol auth (off by default: nothing to accept anyway). |
| `require_rf_match` | Require the CNN's predicted class to equal the claimed node's mapped class, not just clear the confidence bar. |
| `decisions_csv_path` | Where `DecisionLogger` writes. |

## Deployment guide

```bash
.venv/bin/pip install -e ".[authentication]"   # torch/torchvision/scikit-learn

# Train Phase G first if experiment3/runs/checkpoints/best_model.pt doesn't
# exist yet:
.venv/bin/python -m experiment3.train

# Drive the pipeline (fog's own config.yaml + configs/authentication.yaml):
.venv/bin/python -m receiver.cli run --max-packets 100

# Summary + per-device stats:
.venv/bin/python -m receiver.cli stats

# Live dashboard:
.venv/bin/python -m receiver.cli dashboard
```

Moving from the synthetic IQ/energy sources to real hardware requires
editing only `configs/authentication.yaml`:

* `rf_capture.source_type: rtlsdr` once `rf_pipeline/io/rtlsdr_source.py`
  grows a real implementation (constructor signature is already final).
* `energy.monitor_type: ina219` once `authentication/energy_monitor.py`'s
  `INA219EnergyMonitor` is implemented (same pattern).

No other file changes for either swap.

## Troubleshooting

* **`NotImplementedError: RTLSDRIQSource is a stub`** — no RTL-SDR hardware
  integration exists yet anywhere in this repo (`rf_pipeline/io/rtlsdr_source.py`
  is a documented stub). Use `source_type: synthetic` (default) or point
  `source_type: file`/`directory` at a real `.iq`/`.npy`/`.sigmf` capture.
* **`No bursts detected...`** from `RFAuthenticator` — the capture window
  didn't contain a burst above the MAD threshold. Normal for a quiet
  channel or a mismatched synthetic generator; `AuthenticationEngine` treats
  this as "RF identification unavailable" (rejects in `normal`/`high_security`,
  falls back to protocol-only auth in `low_energy`/`adaptive`-resolved-low-energy).
  Tune `burst_detection.threshold_mad` down, or check the transmitter.
* **`ehclap-auth`/`fog` console script: `ModuleNotFoundError`** — a known
  editable-install quirk on very new Python builds (see the root README).
  Use `python -m receiver.cli ...` instead; it always works.
* **Every packet flagged "repeated timestamp"** — LoRa packet timestamps
  are 1-second resolution; a synthetic/test packet rate faster than ~1 Hz
  can make distinct packets share a timestamp, which `ReplayDetector`
  correctly treats as suspicious. Use a realistic LoRa duty-cycle packet
  rate (fog's own `fog/tests` use a fast rate deliberately to skip
  wall-clock sleeps — don't reuse that rate for Phase H replay tests).
* **`FileNotFoundError` for `experiment3/runs/checkpoints/best_model.pt`** —
  train Phase G first (`python -m experiment3.train`), or set
  `model.model_path` to a different checkpoint.
