#include "packet.h"

#include <Arduino.h>
#include <string.h>

#include "crypto_aead.h"

// ---- ASCON helpers over an Exp4Packet's telemetry block ------------------
// Matches experiment4.protocol.ascon_nonce()/associated_data() exactly --
// byte-for-byte copies of the same helpers in firmware/experiment4_sender.ino.
static void build_ascon_nonce(uint8_t out[16], const uint8_t packet_nonce[8], uint16_t node_id, uint32_t seq) {
    memcpy(out, packet_nonce, 8);
    out[8]  = (uint8_t)(seq >> 24);
    out[9]  = (uint8_t)(seq >> 16);
    out[10] = (uint8_t)(seq >> 8);
    out[11] = (uint8_t)(seq & 0xff);
    out[12] = (uint8_t)(node_id >> 8);
    out[13] = (uint8_t)(node_id & 0xff);
    out[14] = 0;
    out[15] = 0;
}

static size_t build_associated_data(uint8_t out[9], uint16_t node_id, uint8_t packet_type, uint8_t auth_level, uint32_t timestamp) {
    out[0] = EXP4_PROTOCOL_VERSION;
    out[1] = (uint8_t)(node_id >> 8);
    out[2] = (uint8_t)(node_id & 0xff);
    out[3] = packet_type;
    out[4] = auth_level;
    out[5] = (uint8_t)(timestamp >> 24);
    out[6] = (uint8_t)(timestamp >> 16);
    out[7] = (uint8_t)(timestamp >> 8);
    out[8] = (uint8_t)(timestamp & 0xff);
    return 9;
}

// Encrypts the 12-byte (voltage,current,power) telemetry block with
// ASCON-128, writing ciphertext+tag into pkt->payload/pkt->auth_tag --
// mirrors experiment4.sender_sim.SimulatedSender._encrypt_telemetry()
// exactly (identical to firmware/experiment4_sender.ino's copy).
static void encrypt_telemetry(Exp4Packet *pkt, const uint8_t *key, float voltage, float current, float power) {
    uint8_t plaintext[12];
    memcpy(plaintext, &voltage, 4);
    memcpy(plaintext + 4, &current, 4);
    memcpy(plaintext + 8, &power, 4);
    // Wire format is big-endian (>fff); ESP32 is little-endian, so byte-swap
    // each 4-byte float in place to match struct.pack(">fff", ...).
    for (int f = 0; f < 3; f++) {
        uint8_t *b = plaintext + f * 4;
        uint8_t tmp;
        tmp = b[0]; b[0] = b[3]; b[3] = tmp;
        tmp = b[1]; b[1] = b[2]; b[2] = tmp;
    }

    uint8_t nonce16[16];
    build_ascon_nonce(nonce16, pkt->nonce, pkt->node_id, pkt->sequence_number);
    uint8_t ad[9];
    size_t ad_len = build_associated_data(ad, pkt->node_id, pkt->packet_type, pkt->auth_level, pkt->timestamp);

    uint8_t ciphertext[12 + CRYPTO_ABYTES];
    unsigned long long clen;
    crypto_aead_encrypt(ciphertext, &clen, plaintext, sizeof(plaintext), ad, ad_len, nullptr, nonce16, key);

    memcpy(pkt->payload, ciphertext, 12);
    memcpy(pkt->auth_tag, ciphertext + 12, EXP4_AUTH_TAG_LEN);
}

void exp4_state_init(Exp4SenderState *state, uint16_t node_id) {
    memset(state, 0, sizeof(*state));
    state->node_id = node_id;
}

static Exp4TxResult build_and_stash(
    Exp4SenderState *state, uint8_t auth_level,
    float voltage_v, float current_a, float power_w,
    uint8_t *out, size_t out_cap)
{
    Exp4Packet pkt = {0};
    pkt.version = EXP4_PROTOCOL_VERSION;
    pkt.node_id = state->node_id;
    pkt.packet_type = EXP4_PKT_DATA;
    pkt.auth_level = auth_level;
    pkt.timestamp = (uint32_t)(millis() / 1000);
    pkt.sequence_number = state->sequence_number++;
    for (int i = 0; i < 8; i++) pkt.nonce[i] = (uint8_t)esp_random();

    if (auth_level == EXP4_AUTH_LIGHT) {
        // No PUF/ECDH/ASCON -- plaintext telemetry, unused auth_tag (all zero).
        uint8_t plaintext[12];
        memcpy(plaintext, &voltage_v, 4);
        memcpy(plaintext + 4, &current_a, 4);
        memcpy(plaintext + 8, &power_w, 4);
        for (int f = 0; f < 3; f++) {
            uint8_t *b = plaintext + f * 4;
            uint8_t tmp;
            tmp = b[0]; b[0] = b[3]; b[3] = tmp;
            tmp = b[1]; b[1] = b[2]; b[2] = tmp;
        }
        memcpy(pkt.payload, plaintext, 12);
        pkt.payload_len = 12;
    } else if (auth_level == EXP4_AUTH_NORMAL) {
        encrypt_telemetry(&pkt, state->puf_key, voltage_v, current_a, power_w);
        pkt.payload_len = 12;
    } else { // EXP4_AUTH_FULL
        encrypt_telemetry(&pkt, state->session_key, voltage_v, current_a, power_w);
        pkt.payload_len = 12;
    }

    Exp4TxResult result = {0};
    result.wire_len = exp4_packet_serialize(&pkt, out, out_cap);
    result.ok = result.wire_len > 0;
    result.sequence_number = pkt.sequence_number;
    result.auth_level = auth_level;

    if (result.ok) {
        memcpy(state->last_wire, out, result.wire_len);
        state->last_wire_len = result.wire_len;
        state->has_last_wire = true;
        state->last_auth_level = auth_level;
        state->last_sequence_number = pkt.sequence_number;
        state->last_voltage_v = voltage_v;
        state->last_current_a = current_a;
        state->last_power_w = power_w;
    }
    return result;
}

// Wire layout (exp4_wire.h): ... nonce(8) rssi(2) snr(2) payload_length(2)
// payload(N) auth_tag(16) crc16(2). auth_tag always sits in the last 18
// bytes before the frame's own trailing crc16, regardless of payload
// length, so both mutators locate it from the end of the buffer rather
// than recomputing the fixed-header offset.
static uint8_t *locate_auth_tag(uint8_t *wire, size_t wire_len) {
    return wire + wire_len - 2 /* crc16 */ - EXP4_AUTH_TAG_LEN;
}

static bool tag_is_all_zero(const uint8_t *tag) {
    for (int i = 0; i < EXP4_AUTH_TAG_LEN; i++) {
        if (tag[i] != 0) return false;
    }
    return true;
}

// XORs one random byte of `region` with 0xFF, then refreshes the frame's
// crc16 -- byte-exact match for experiment4.sim24h.attacks.apply_forgery()/
// experiment4.runner._maybe_tamper()'s ``data[idx] ^= 0xFF`` corruption
// (not a single-bit flip). crc is a hop-local integrity check (recomputed
// by the real gateway on every hop, see experiment4/gateway.py) and is not
// part of what forge/tamper are meant to exercise, so corrupting it too
// would just get the frame dropped as BAD_CRC before it ever reaches
// authentication.
static void flip_one_byte_and_refresh_crc(uint8_t *wire, size_t wire_len, uint8_t *region, size_t region_len) {
    size_t idx = esp_random() % region_len;
    region[idx] ^= 0xFF;
    uint16_t crc = exp4_crc16_ccitt(wire, wire_len - 2);
    exp4_put_u16(wire + wire_len - 2, crc);
}

Exp4TxResult exp4_build_normal_packet(
    Exp4SenderState *state, uint8_t auth_level,
    float voltage_v, float current_a, float power_w,
    uint8_t *out, size_t out_cap)
{
    return build_and_stash(state, auth_level, voltage_v, current_a, power_w, out, out_cap);
}

Exp4TxResult exp4_build_forged_packet(
    Exp4SenderState *state, uint8_t auth_level,
    float voltage_v, float current_a, float power_w,
    uint8_t *out, size_t out_cap)
{
    Exp4TxResult result = build_and_stash(state, auth_level, voltage_v, current_a, power_w, out, out_cap);
    if (!result.ok) return result;

    uint8_t *tag = locate_auth_tag(out, result.wire_len);
    if (!tag_is_all_zero(tag)) {
        // FULL/NORMAL: corrupt the real ASCON tag -- an attacker without
        // the key cannot produce a valid one. Mirrors
        // experiment4.sim24h.attacks.apply_forgery() exactly.
        flip_one_byte_and_refresh_crc(out, result.wire_len, tag, EXP4_AUTH_TAG_LEN);
    } else {
        // LIGHT carries no tag ("forging" one is meaningless) -- fall back
        // to a payload byte-flip, same as apply_forgery()'s LIGHT branch.
        // Payload starts right after the fixed 27-byte pre-payload header
        // (see exp4_wire.h's exp4_packet_serialize()); payload_length
        // itself sits at header bytes [25,26].
        uint8_t *payload = out + 27;
        size_t payload_len = (size_t)((out[25] << 8) | out[26]);
        if (payload_len > 0) flip_one_byte_and_refresh_crc(out, result.wire_len, payload, payload_len);
    }
    memcpy(state->last_wire, out, result.wire_len);
    state->last_wire_len = result.wire_len;
    result.kind = EXP4_TX_FORGED;
    return result;
}

Exp4TxResult exp4_build_tampered_packet(
    Exp4SenderState *state, uint8_t auth_level,
    float voltage_v, float current_a, float power_w,
    uint8_t *out, size_t out_cap)
{
    Exp4TxResult result = build_and_stash(state, auth_level, voltage_v, current_a, power_w, out, out_cap);
    if (!result.ok) return result;

    // Corrupt payload (ciphertext for FULL/NORMAL, plaintext for LIGHT),
    // leave auth_tag untouched -- mirrors experiment4.runner._maybe_tamper()
    // exactly: models a bit error / forged plaintext in flight, which an
    // AEAD tag is supposed to catch (and which LIGHT, by design, cannot).
    uint8_t *payload = out + 27;
    size_t payload_len = (size_t)((out[25] << 8) | out[26]);
    if (payload_len > 0) {
        flip_one_byte_and_refresh_crc(out, result.wire_len, payload, payload_len);
        memcpy(state->last_wire, out, result.wire_len);
        state->last_wire_len = result.wire_len;
    }
    result.kind = EXP4_TX_TAMPERED;
    return result;
}

size_t exp4_build_key_exchange_packet(
    Exp4SenderState *state, const uint8_t *own_pub, size_t own_pub_len,
    uint8_t *out, size_t out_cap)
{
    Exp4Packet kx = {0};
    kx.version = EXP4_PROTOCOL_VERSION;
    kx.node_id = state->node_id;
    kx.packet_type = EXP4_PKT_KEY_EXCHANGE;
    kx.auth_level = EXP4_AUTH_FULL;
    kx.timestamp = (uint32_t)(millis() / 1000);
    kx.sequence_number = state->sequence_number++;
    for (int i = 0; i < 8; i++) kx.nonce[i] = (uint8_t)esp_random();
    encrypt_telemetry(&kx, state->puf_key, 0.0f, 0.0f, 0.0f); // sets kx.payload[0..12), kx.auth_tag
    if (12 + own_pub_len > EXP4_MAX_PAYLOAD_LEN) return 0;
    memcpy(kx.payload + 12, own_pub, own_pub_len);
    kx.payload_len = 12 + (uint16_t)own_pub_len;

    return exp4_packet_serialize(&kx, out, out_cap);
}

Exp4TxResult exp4_build_replay_packet(Exp4SenderState *state, uint8_t *out, size_t out_cap) {
    Exp4TxResult result = {0};
    result.kind = EXP4_TX_REPLAY;
    if (!state->has_last_wire || state->last_wire_len == 0 || state->last_wire_len > out_cap) {
        result.ok = false;
        return result;
    }
    memcpy(out, state->last_wire, state->last_wire_len);
    result.ok = true;
    result.wire_len = state->last_wire_len;
    result.sequence_number = state->last_sequence_number;
    result.auth_level = state->last_auth_level;
    return result;
}
