/*
 * Experiment 4 hardware-validation "packet generation options" -- builds
 * normal / replayed / forged / tampered telemetry DATA packets on top of
 * the unmodified EH-CLAP wire encoder (exp4_wire.h) and payload convention
 * (experiment4/protocol.py's telemetry-block-then-trailer layout, ASCON
 * nonce/associated-data construction).
 *
 * This is NOT a new protocol: every byte a "normal" packet from here puts
 * on the air is identical to what firmware/experiment4_sender.ino sends
 * for the same auth_level/telemetry/key. "replay"/"forge"/"tamper" exist
 * only to exercise the fog's *existing* verification paths for the
 * hardware smoke test, mirroring the exact corruption each already has a
 * canonical Python definition for:
 *
 *   - forge  -- XOR one byte of auth_tag with 0xFF (payload, for LIGHT
 *               packets which carry no tag) ==
 *               experiment4.sim24h.attacks.apply_forgery()
 *   - tamper -- XOR one byte of payload with 0xFF, leave auth_tag untouched
 *               == experiment4.runner._maybe_tamper()
 *   - replay -- resend the last transmitted wire frame verbatim, byte for
 *               byte == experiment4.runner._maybe_replay()
 *
 * No replay protection, ModeSelector, ASCON, or authentication logic is
 * reimplemented or bypassed here -- this module only *constructs* frames;
 * the fog's unmodified fog.replay.protection.ReplayProtector /
 * experiment4.auth_engine.Experiment4AuthEngine are what actually accept
 * or reject them.
 */
#ifndef EXP4_TESTPACKET_H_
#define EXP4_TESTPACKET_H_

#include <stdint.h>
#include <stddef.h>
#include "exp4_wire.h"

#define EXP4_WIRE_BUFFER_SIZE 160

// Per-node state this module needs across calls: key material (set once at
// boot / on FULL-session establishment), the running sequence counter, and
// the last frame actually transmitted (so `replay` has something to resend).
typedef struct {
    uint16_t node_id;
    uint32_t sequence_number;

    uint8_t  puf_key[16];       // NORMAL mode + FULL mode's key-exchange packet
    bool     puf_key_valid;

    uint8_t  session_key[16];   // FULL mode's ECDH-derived session key
    bool     session_established;

    uint8_t  last_wire[EXP4_WIRE_BUFFER_SIZE];
    size_t   last_wire_len;
    bool     has_last_wire;

    // Populated by every exp4_build_*_packet() call below, for the serial
    // console / OLED (display.h) -- not used by packet construction itself.
    uint8_t  last_auth_level;
    uint32_t last_sequence_number;
    float    last_voltage_v;
    float    last_current_a;
    float    last_power_w;
} Exp4SenderState;

typedef enum {
    EXP4_TX_NORMAL,
    EXP4_TX_REPLAY,
    EXP4_TX_FORGED,
    EXP4_TX_TAMPERED,
} Exp4TxKind;

typedef struct {
    bool       ok;      // false only for EXP4_TX_REPLAY with no prior packet sent
    Exp4TxKind kind;
    size_t     wire_len;
    uint32_t   sequence_number;
    uint8_t    auth_level;
} Exp4TxResult;

void exp4_state_init(Exp4SenderState *state, uint16_t node_id);

// Builds a fresh DATA packet for `auth_level` (EXP4_AUTH_FULL/NORMAL/LIGHT)
// carrying (voltage_v, current_a, power_w), encrypts it under the
// appropriate key (session_key for FULL, puf_key for NORMAL, plaintext for
// LIGHT -- exactly experiment4/protocol.py's convention), serializes it
// into `out`, stashes it as state->last_wire, and returns the result.
// Caller (sender_exp4.ino) is responsible for having established a FULL
// session first if auth_level == EXP4_AUTH_FULL.
Exp4TxResult exp4_build_normal_packet(
    Exp4SenderState *state, uint8_t auth_level,
    float voltage_v, float current_a, float power_w,
    uint8_t *out, size_t out_cap);

// Same as exp4_build_normal_packet(), then XORs one byte of auth_tag (or
// payload, for LIGHT which carries none) with 0xFF before returning -- see
// file header.
Exp4TxResult exp4_build_forged_packet(
    Exp4SenderState *state, uint8_t auth_level,
    float voltage_v, float current_a, float power_w,
    uint8_t *out, size_t out_cap);

// Same as exp4_build_normal_packet(), then XORs one byte of payload with
// 0xFF, leaving auth_tag untouched -- see file header.
Exp4TxResult exp4_build_tampered_packet(
    Exp4SenderState *state, uint8_t auth_level,
    float voltage_v, float current_a, float power_w,
    uint8_t *out, size_t out_cap);

// Copies state->last_wire verbatim into `out` -- nothing modified,
// including sequence_number/nonce. result.ok == false if no packet has
// been sent yet this boot.
Exp4TxResult exp4_build_replay_packet(Exp4SenderState *state, uint8_t *out, size_t out_cap);

// Builds a FULL-mode session-establishment KEY_EXCHANGE packet: a
// zero-valued telemetry block encrypted under puf_key (authenticates the
// exchange itself; no real telemetry rides on this packet) with the
// sender's ephemeral ECDH public key (`own_pub`, `own_pub_len` bytes, SEC1
// uncompressed) appended as the trailer -- byte-identical in construction
// to firmware/experiment4_sender.ino's inline FULL-session-establishment
// code. Returns the serialized length, or 0 on failure (buffer too small).
size_t exp4_build_key_exchange_packet(
    Exp4SenderState *state, const uint8_t *own_pub, size_t own_pub_len,
    uint8_t *out, size_t out_cap);

#endif /* EXP4_TESTPACKET_H_ */
