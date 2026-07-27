# EH-CLAP v3 firmware

| Directory | What it is |
|---|---|
| `experiment1_sender/`, `experiment5_sender/`, `sender_node02.ino` | Experiment 1 / Experiment 5 dedicated hardware firmware (pre-existing). |
| `experiment4_sender/` | Experiment 4's software-integration sender firmware (pre-existing) -- the same 100-packets-per-mode measurement run `experiment4/results/` is built from. |
| `shared/ehclap_protocol/` | Canonical reference copies of the reused EH-CLAP v3 protocol building blocks (wire encoder, ASCON-128, PUF fuzzy-extractor). See its README for why sender firmware carries physical (not `#include`d) copies. |
| **`sender_exp4/`** | **Experiment 4 hardware-validation (smoke-test) sender** -- this deliverable. |
| **`gateway_exp4/`** | **Experiment 4 hardware-validation gateway** -- this deliverable. |

## What `sender_exp4/` + `gateway_exp4/` are for

Experiments 2 and 5 already have dedicated hardware-validation firmware
(`experiment2/firmware/experiment2_sender/`, `firmware/experiment5_sender/`).
Experiment 4 did not, despite reusing the same Heltec WiFi LoRa 32 V3
platform -- `sender_exp4/` + `gateway_exp4/` close that gap: a real bench
smoke test that the *existing, frozen* EH-CLAP protocol (packet format,
ASCON, PUF, ECDH, replay protection, ACK/NACK, the unmodified fog
authentication engine) works end to end on hardware, not just in
`experiment4/`'s software simulation. It is not a new experiment and not a
new protocol -- see `sender_exp4/README.md`'s and `gateway_exp4/README.md`'s
file headers for exactly what is reused vs. added.

```
sender_exp4  --LoRa-->  gateway_exp4  --USB serial-->  fog (PC, unmodified)
sender_exp4  <--LoRa--  gateway_exp4  <--USB serial--  fog
```

## Acceptance criteria

| Criterion | Where |
|---|---|
| Existing EH-CLAP protocol reused, not redesigned | `shared/ehclap_protocol/`, `sender_exp4/exp4_wire.h`+`ascon_ref.*`+`puf_fuzzy_extractor.h` -- byte-identical to `firmware/experiment4_sender/`. |
| Sender transmits valid packets | `sender_exp4/packet.cpp`'s `exp4_build_normal_packet()`, periodic auto-send in `sender_exp4.ino`'s `loop()`. |
| Gateway forwards packets, no auth decision | `gateway_exp4/gateway_exp4.ino` + `forwarder.cpp` -- never parses `packet_type`/`auth_level`/payload. |
| Fog authenticates packets | Unmodified -- `gateway_exp4` speaks `fog.io.serial_source.SerialPacketSource`'s exact wire framing, no fog code touched. |
| FULL/NORMAL/LIGHT selectable | Automatic (voltage thresholds, `configs/experiment4.yaml`-synced) by default; `mode full`/`mode normal`/`mode light` serial commands override. |
| `replay` command works | `sender_exp4/packet.cpp`'s `exp4_build_replay_packet()` -- resends the last frame verbatim. |
| `forge` command works | `exp4_build_forged_packet()` -- corrupts `auth_tag` (or payload, for LIGHT), mirroring `experiment4.sim24h.attacks.apply_forgery()`. |
| `tamper` command works | `exp4_build_tampered_packet()` -- corrupts payload only, mirroring `experiment4.runner._maybe_tamper()`. |
| ACK/NACK displayed | `sender_exp4/display.cpp`'s `exp4_decode_ack()` + console block, populated from the real LoRa round trip through the gateway. |
| Serial logging complete | `sender_exp4`'s console block + CSV line every transmission (see its README); `gateway_exp4`'s optional `Serial1` debug log. |
| No protocol modification | Nothing in either firmware changes packet layout, ASCON, PUF reconstruction, ECDH, or replay-protection semantics -- only constructs/corrupts frames for the fog's existing verification to accept or reject. |

## Build

Both `sender_exp4/` and `gateway_exp4/` compile, unmodified, from either:

- **Arduino IDE** -- open the `.ino` in each folder directly (board:
  "Heltec WiFi LoRa 32(V3)").
- **PlatformIO** -- `pio run` from inside each folder; each `platformio.ini`
  sets `src_dir = .` so PlatformIO builds the same files Arduino IDE does,
  not a separate `src/` copy.

Per-directory details (libraries, wiring, serial protocol, commands) are in
each folder's own `README.md`.

Like every other sketch in this repo, neither has been compiled or flashed
against real hardware in this development environment (no Arduino
toolchain available here) -- verify on your bench before relying on
results, in particular `gateway_exp4`'s debug-UART pin assignment and both
boards' `ENABLE_LORA` flag.
