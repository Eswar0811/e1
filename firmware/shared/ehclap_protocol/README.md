# EH-CLAP v3 protocol building blocks -- canonical reference copies

This directory is the **single source of truth** for the firmware-side
pieces of the EH-CLAP v3 protocol that `sender_exp4/` and `gateway_exp4/`
(Experiment 4's hardware-validation smoke-test firmware) reuse verbatim:

| File                       | Reused from                                              | Owns                                                                 |
|-----------------------------|-----------------------------------------------------------|-----------------------------------------------------------------------|
| `packet.h`                  | `firmware/experiment4_sender/packet.h`                    | `Exp4Packet` struct + `exp4_packet_serialize()`, matching `fog/protocol/packet.py`'s wire format byte-for-byte. |
| `ascon_ref.h` / `ascon_ref.cpp` | `firmware/experiment4_sender/ascon_ref.{h,cpp}` (originally from `experiment2/firmware/experiment2_sender/`) | ASCON-128 v1.2 AEAD (public-domain ascon-c reference port). |
| `crypto_aead.h`             | `firmware/experiment4_sender/crypto_aead.h`                | `crypto_aead_encrypt()/decrypt()` public API for `ascon_ref.cpp`. |
| `puf_fuzzy_extractor.h`     | `firmware/experiment4_sender/puf_fuzzy_extractor.h`        | On-device SRAM-PUF fuzzy-extractor reconstruction + HKDF-SHA256, matching `experiment4/crypto/puf.py`. |

**No byte of protocol logic differs** from `firmware/experiment4_sender/`
(Experiment 4's existing sender firmware) or from the Python reference
implementation under `fog/protocol/` and `experiment4/`. This directory
exists only to give the hardware-validation firmware (`sender_exp4/`,
`gateway_exp4/`) one place to diff against, not a second implementation.

## Why these files are duplicated into `sender_exp4/`, not `#include`d from here

Arduino IDE compiles a sketch folder's own contents (plus an optional
`src/` subfolder) — it has no notion of a sibling `../shared/` directory.
This repo's existing sender firmware (`experiment2_sender`, `experiment4_sender`,
`experiment5_sender`) already established the convention of carrying
byte-identical copies of `ascon_ref.cpp/.h`/`crypto_aead.h` in each sketch
folder rather than sharing a build-system-specific include path, specifically
so `.ino` files stay compilable, unmodified, in both plain Arduino IDE and
PlatformIO. `sender_exp4/` and `gateway_exp4/` follow the same convention:
their copies of these files are identical to the ones here.

If you change protocol logic here, mirror the change into
`firmware/experiment4_sender/`, `firmware/sender_exp4/`, and
`firmware/gateway_exp4/` (grep for the filename) and re-run
`diff` across all copies before flashing -- or, better, don't: the whole
point of Experiment 4's hardware validation is that the protocol is
**frozen**. See `firmware/sender_exp4/README.md` and
`experiment4/README.md`.
