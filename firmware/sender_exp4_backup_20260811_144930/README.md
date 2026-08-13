# Experiment 4 hardware-validation sender (`sender_exp4`)

Hardware-validation (smoke-test) firmware for the EH-CLAP v3 sender node.
**Not a new protocol** -- every packet this firmware puts on the air is
byte-identical, for the same auth level/telemetry/key, to what
`firmware/experiment4_sender.ino` (Experiment 4's existing software-only
sender) sends. This firmware only adds serial-console instrumentation and
on-demand replay/forgery/tampering packet generation so the frozen protocol
can be exercised on the real Heltec WiFi LoRa 32 V3 + gateway_exp4 + the
unmodified fog stack, the same way Experiments 2 and 5 already validate
their own hardware paths.

## Files

| File                  | Role                                                                 |
|-------------------------|-----------------------------------------------------------------------|
| `sender_exp4.ino`       | Setup/loop orchestration: INA219 read, PUF cold-boot, FULL-mode ECDH session bootstrap, mode selection, serial command dispatch, periodic auto-send. |
| `packet.h` / `.cpp`     | "Packet generation options": builds normal / replayed / forged / tampered DATA packets. |
| `display.h` / `.cpp`    | OLED + serial console block + CSV log line rendering, ACK/NACK decode. |
| `commands.h` / `.cpp`   | Non-blocking serial command parser. |
| `exp4_wire.h`, `ascon_ref.{h,cpp}`, `crypto_aead.h`, `puf_fuzzy_extractor.h`, `provisioning_data.h` | Reused verbatim -- see `firmware/shared/ehclap_protocol/README.md`. |

## Hardware

- Heltec WiFi LoRa 32 V3 (ESP32-S3 + SX1262)
- INA219 current/voltage sensor (I2C, `Wire`)
- Energy-harvesting module + supercapacitor feeding the board's supply rail
  (the INA219 measures this rail -- see "Battery Voltage" vs. "Harvest
  Voltage" note below)
- SRAM-PUF: no extra hardware -- reconstructed from the board's own onboard
  SRAM at cold boot (`.noinit` region), same technique as
  `firmware/experiment1_sender.ino`
- Onboard SSD1306 OLED (optional -- firmware degrades gracefully if absent)
- USB serial

Before flashing, generate this node's PUF provisioning data with
`experiment4.crypto.provisioning_export.render_c_header()` (same tool
`firmware/experiment4_sender/provisioning_data.h`'s header comment
describes) and paste it into `provisioning_data.h`, replacing the
placeholder `node_id=1` data currently there.

## Build

Both toolchains compile this folder's files unmodified:

- **Arduino IDE**: open `sender_exp4.ino` directly (folder name matches
  sketch name, as required). Board: "Heltec WiFi LoRa 32(V3)" under the
  Heltec ESP32 board package. Requires the Heltec ESP32 Dev-Boards library
  and Adafruit INA219 library installed via Library Manager.
- **PlatformIO**: `pio run` from this directory -- `platformio.ini` points
  `src_dir` at this folder so it builds the same `.ino`/`.cpp`/`.h` files,
  not a separate copy.

## Serial protocol

115200 baud. On boot, prints build info, device ID, and the command list.
Every transmission (periodic or command-triggered) prints the spec's
console block:

```
=========================
EH-CLAP EXPERIMENT 4
=========================
Node ID              : ...
Battery Voltage      : ...
Harvest Voltage      : ...
Harvest Current      : ...
Authentication Mode  : FULL|NORMAL|LIGHT
Packet Number        : ... (NORMAL|REPLAY|FORGED|TAMPERED)
Sequence Number       : ...
ACK/NACK             : ACK|NACK|N/A
Decision             : AUTH_SUCCESS|AUTH_REPLAY|.../N/A
Latency              : ... ms
RSSI                 : ... dBm
SNR                  : ... dB
```

followed by a `CSV,...` line (see `display.cpp`'s `exp4_print_csv_line()`
for the exact field order) for spreadsheet/plotting import.

`ACK/NACK`/`Decision`/`Latency`/`RSSI`/`SNR` read "N/A" whenever no reply
frame comes back within `LORA_RX_TIMEOUT_MS` -- expected with `ENABLE_LORA
0` (the default; this firmware, like every other sketch in this repo, is
not compiled/flashed against real hardware in this development
environment) or if `gateway_exp4` / the fog PC are not powered on. Flip
`ENABLE_LORA` to `1` in `sender_exp4.ino` once both boards and the fog
serial link are on the bench.

Note: this board carries a single INA219, wired to the supercap/harvest
rail, per the reused Experiment 4 hardware design -- "Battery Voltage" and
"Harvest Voltage"/"Harvest Current" in the console block are therefore the
same measurement, not two independent sensors.

### Commands

| Command       | Effect                                                                 |
|-----------------|---------------------------------------------------------------------------|
| `mode full`     | Force FULL (PUF+ECDH+ASCON) for all subsequent transmissions.             |
| `mode normal`   | Force NORMAL (PUF+ASCON).                                                  |
| `mode light`    | Force LIGHT (plaintext, no auth_tag).                                     |
| `send`          | Transmit one normal telemetry packet immediately.                          |
| `replay`        | Resend the last transmitted frame verbatim (same sequence/nonce/tag) -- should be rejected by the fog's replay protector. |
| `forge`         | Transmit a fresh packet with a corrupted auth_tag (or payload, for LIGHT) -- should be rejected as AUTH_FAIL. |
| `tamper`        | Transmit a fresh packet with corrupted payload, valid-looking tag left in place -- should be rejected as AUTH_FAIL (LIGHT mode has no tag to catch this, by design). |
| `status`        | Print a short battery/harvest/mode/packet-count summary without transmitting. |

Without any `mode ...` override, auth mode is selected automatically from
bus voltage against `LOW_THRESHOLD_V`/`HIGH_THRESHOLD_V` (kept in sync with
`configs/experiment4.yaml`'s `thresholds.*`), exactly like
`firmware/experiment4_sender.ino`. A `mode ...` override is sticky until
the next power cycle.

## What this firmware does not do

Per the brief: no protocol redesign, no bypassing of replay protection, no
modification of authentication or `ModeSelector`. `forge`/`tamper` corrupt
a genuine, freshly built packet exactly the way
`experiment4.sim24h.attacks.apply_forgery()` /
`experiment4.runner._maybe_tamper()` already define those attacks in
software -- they do not reimplement or special-case verification; the
fog's unmodified `experiment4.auth_engine.Experiment4AuthEngine` /
`fog.replay.protection.ReplayProtector` decide the outcome, same as always.
