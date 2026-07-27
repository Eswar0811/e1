# experiment4 -- Energy-Adaptive Authentication

Part of **EH-CLAP v3**. Authentication complexity (`FULL`/`NORMAL`/`LIGHT`)
switches automatically with harvested-energy (bus voltage) availability,
across the existing Sender -> Gateway -> Fog architecture. Nothing in
`fog/`, `authentication/`, `receiver/`, `puf_simulation/`, or any other
existing experiment is rewritten -- see "What's reused vs. new" below.

## Architecture

```
SimulatedSender (experiment4.sender_sim)        <-- swap for firmware/experiment4_sender/*.ino over real Serial/LoRA
        |  reads INA219 (simulated), selects mode, builds a real Packet
        |  (real PUF-derived key / real ECDH / real ASCON -- never mocked)
        v
Gateway (experiment4.gateway)                     [attaches RSSI/SNR, decides nothing, forwards]
        |
PacketProcessor (fog.core.processor, UNMODIFIED)  [parse -> authenticate -> replay-check -> DB -> ack -> log]
        |                                          the only new piece plugged into it:
Experiment4AuthEngine (experiment4.auth_engine)   [dispatches FULL/NORMAL/LIGHT verification by packet.auth_level]
        |
ResultsLogger -> experiment4_results.csv          (experiment4.decision_logger)
        |
analysis.py -> experiment4_summary.csv            [success rate, PDR, FAR/FRR, mode distribution, ...]
        |
plots.py -> 6 required figures                    [matplotlib only, Agg backend]
        |
cli.py                                            [`ehclap-exp4` Typer app: run / analyze / plots / all]
```

| File | Responsibility |
|---|---|
| `config.py` | Pydantic schema + loader for `configs/experiment4.yaml` |
| `protocol.py` | `AuthMode` <-> `fog.protocol.enums.AuthLevel` mapping, telemetry pack/unpack, ASCON nonce/AD derivation -- the payload convention layered on the *unmodified* `fog.protocol.Packet` envelope |
| `crypto/ascon.py` | ASCON-128 (`ascon128v12`) AEAD -- pure-Python port, validated against real `ascon-c` v1.2.6.1 KAT vectors |
| `crypto/ecdh.py` | ECDH-P256 via the `cryptography` package (never reimplemented) + HKDF-SHA256 session-key derivation |
| `crypto/puf.py` | SRAM-PUF provisioning (enrollment) + on-device key reconstruction, entirely via `puf_simulation`'s real engines |
| `crypto/provisioning_export.py` | Renders a provisioned device's helper data as the C header `firmware/experiment4_sender/provisioning_data.h` expects |
| `crypto/experiment2_energy.py` | Real per-primitive energy/duration statistics parsed from experiment2's actual measured benchmark logs (not estimates) -- feeds `TimingConfig`'s defaults |
| `mode_selector.py` | Voltage -> `FULL`/`NORMAL`/`LIGHT`, thresholds from `configs/experiment4.yaml`, never hardcoded |
| `auth_engine.py` | `Experiment4AuthEngine` -- drop-in `auth_engine=` for the unmodified `fog.core.processor.PacketProcessor` |
| `gateway.py` | Forwards packets, attaches simulated RSSI/SNR, verifies/decides nothing |
| `sender_sim.py` | Software-only stand-in for the firmware sender (INA219 trace, mode selection, real crypto, builds real `Packet`s) |
| `runner.py` | Orchestrates Sender -> Gateway -> Fog -> Gateway -> Sender for `packets_per_mode` packets/mode/node |
| `decision_logger.py` / `analysis.py` / `plots.py` | `experiment4_results.csv` -> `experiment4_summary.csv` -> 6 figures |
| `cli.py` | The `ehclap-exp4` Typer CLI |
| `tests/` | pytest suite: ASCON KAT vectors, ECDH, PUF reconstruction, protocol, mode selection, auth engine (unit, all three modes), gateway, analysis, provisioning export, and an end-to-end runner smoke test |

## Installation

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pip install -e ".[experiment4]"   # cryptography, for ECDH-P256
```

## Running

```bash
ehclap-exp4 run          # Sender -> Gateway -> Fog -> Gateway -> Sender -> experiment4_results.csv
ehclap-exp4 analyze      # -> experiment4_summary.csv
ehclap-exp4 plots        # 6 required figures
ehclap-exp4 all          # all three, in order
ehclap-exp4 show-config
```

## Authentication modes

| Mode | Voltage | Operations | Notes |
|---|---|---|---|
| `FULL` | `>= high_threshold` (4.20V default) | SRAM PUF + ECDH-P256 + ASCON-128 | PUF-tagged `KEY_EXCHANGE` establishes a per-session ECDH key once; subsequent `DATA` packets use it |
| `NORMAL` | `[low_threshold, high_threshold)` (3.40-4.20V default) | SRAM PUF + ASCON-128 | Static, long-term PUF-derived key, no ECDH |
| `LIGHT` | `< low_threshold` | Device ID + sequence number + CRC + replay protection | No PUF/ECDH/ASCON -- lowest energy, **no cryptographic tamper detection** (see below) |

Mode selection happens on the sender (`selectAuthMode()`/`ModeSelector`);
the gateway never decides a mode -- it only forwards `packet.auth_level`
(which already carries the mode), telemetry, and RSSI/SNR. Verification
is entirely mode-dispatched at the fog (`Experiment4AuthEngine`). Replay
protection (`fog.replay.protection.ReplayProtector`) runs in every mode,
unconditionally, as the processor's own separate post-authentication
stage -- unchanged from how it already worked before Experiment 4.

**Deliberate security/energy tradeoff, not a bug:** `experiment4/analysis.py`
computes a false-acceptance rate (FAR) per mode by injecting corrupted
packets. `FULL`/`NORMAL` reject essentially 100% of them (ASCON's AEAD tag
catches any ciphertext corruption); `LIGHT` accepts all of them, because
by the brief's own design it performs no cryptographic verification at
all. This is the experiment's central result, not something to "fix."

## What's reused vs. new

**Reused, unmodified:** `fog.protocol.Packet`'s wire format (no new
field -- Experiment 4's mode/voltage/current/power ride inside the
existing `payload`/`auth_tag`/`auth_level` fields), `fog.core.processor.PacketProcessor`,
`fog.replay.protection.ReplayProtector`, `fog.auth.keystore.KeyStore`,
`fog.protocol.ack`/`crc`, every `fog.io` packet source, and
`puf_simulation`'s enrollment/helper-data/reconstruction/KDF engines. The
only change to existing code is three new, additive `AuthLevel` members in
`fog/protocol/enums.py` (`PUF_ECDH_ASCON`/`PUF_ASCON`/`LIGHTWEIGHT`) --
existing values, and every existing test, are untouched.

**New:** `experiment4/` itself, `firmware/experiment4_sender/packet.h`
(a firmware-side encoder for the existing wire format) and
`puf_fuzzy_extractor.h` (on-device fuzzy-extractor reconstruction --
`puf_simulation.helper_data.ecc.bch` is an explicit, documented
placeholder with no real decoder to reuse, so this ports
`puf_simulation.helper_data.ecc.repetition.RepetitionCode`, the one
fully-implemented ECC backend, to C instead). `ascon_ref.cpp`/`.h`/
`crypto_aead.h` under `firmware/experiment4_sender/` are byte-identical
copies of `experiment2/firmware/experiment2_sender`'s existing, already
NIST-LWC-KAT-verified ASCON port -- not re-derived.

## Firmware vs. software-only run

`firmware/experiment4_sender/experiment4_sender.ino` is real ESP32
firmware (Heltec WiFi LoRa 32 V3): real INA219 telemetry, real cold-boot
SRAM PUF capture, real ECDH-P256 (mbedTLS) and ASCON-128, real on-device
fuzzy-extractor key reconstruction. Per this repo's own established
convention for every prior `.ino` file, it is **not compiled or flashed
against real hardware in this environment** (no Arduino toolchain
available here) -- verify on your bench.

`experiment4.sender_sim.SimulatedSender` is the hardware-free stand-in
that lets the full pipeline run and be tested today: same mode-selection
logic, and the *same* cryptographic primitives (`experiment4.crypto.ascon`/
`.ecdh`/`.puf`) the firmware uses, driving `authentication.energy_monitor
.SimulatedEnergyMonitor` (reused unchanged) instead of a real INA219.
`experiment4/runner.py` runs Sender -> Gateway -> Fog -> Gateway -> Sender
entirely in-process against real, unmocked crypto -- there is no separate
gateway board or real over-the-air LoRa receiver anywhere in this repo
(the "gateway" role is a Python component, as it already was before
Experiment 4); see `experiment4/gateway.py`'s docstring.

## Provisioning a device

```python
from experiment4.config import load_experiment4_config
from experiment4.crypto import puf
from experiment4.crypto.provisioning_export import render_c_header

cfg = load_experiment4_config()
ecc = puf.build_ecc(cfg.puf.ecc.repetition_factor, cfg.puf.ecc.secret_length_bits)
device = puf.provision_device(
    node_id=1,
    synthetic_config=cfg.puf.synthetic,   # swap for a real captured cold-boot dataset when available
    enrollment_config=cfg.puf.enrollment,
    ecc=ecc,
    crypto_config=cfg.puf.crypto,
    rng_seed=cfg.puf.provisioning_seed,
)
open("firmware/experiment4_sender/provisioning_data.h", "w").write(
    render_c_header(device, hkdf_info=cfg.puf.crypto.hkdf_info)
)
# device.device_key.key_bytes.hex() -> load into the fog's KeyStore
# (mirrors fog.auth.keystore.SimulatedKeyProvider/FirmwareKeyProvider)
```
