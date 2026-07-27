/*
 * EH-CLAP v3 wire-format packet -- byte-identical copy of
 * firmware/shared/ehclap_protocol/packet.h (== firmware/experiment4_sender/
 * packet.h), reused verbatim. Renamed to exp4_wire.h in this directory only
 * to avoid colliding with this sketch's own packet.h/packet.cpp (the
 * hardware-validation "packet generation options" module -- normal/replay/
 * forged/tampered -- built on top of this encoder, not a replacement for
 * it). No field, struct layout, or byte order differs from the original.
 *
 *   version(1) node_id(2) packet_type(1) auth_level(1) timestamp(4)
 *   sequence_number(4) nonce(8) rssi(2,signed) snr(2,signed)
 *   payload_length(2) payload(N) auth_tag(16) crc16(2)
 *
 * all big-endian (struct format ">BHBBII8shhH" + payload + "16sH" in the
 * Python source, see fog/protocol/packet.py). rssi/snr are always 0 here --
 * the *receiving* radio measures them, never the sender; gateway_exp4
 * fills them in before forwarding to the fog, exactly as
 * experiment4/gateway.py does for the software-only path.
 */
#ifndef EXP4_PACKET_H_
#define EXP4_PACKET_H_

#include <stdint.h>
#include <string.h>

#define EXP4_PROTOCOL_VERSION 3
#define EXP4_NONCE_LEN        8
#define EXP4_AUTH_TAG_LEN     16
#define EXP4_MAX_PAYLOAD_LEN  96

// fog.protocol.enums.PacketType
#define EXP4_PKT_DATA          0x01
#define EXP4_PKT_ACK           0x02
#define EXP4_PKT_KEY_EXCHANGE  0x0A

// fog.protocol.enums.AuthLevel -- the 0x1x Experiment-4 tier, additive to
// the original 0x0x HMAC scheme (see that module's docstring).
#define EXP4_AUTH_FULL   0x10  // PUF_ECDH_ASCON
#define EXP4_AUTH_NORMAL 0x11  // PUF_ASCON
#define EXP4_AUTH_LIGHT  0x12  // LIGHTWEIGHT

typedef struct {
    uint8_t  version;
    uint16_t node_id;
    uint8_t  packet_type;
    uint8_t  auth_level;
    uint32_t timestamp;
    uint32_t sequence_number;
    uint8_t  nonce[EXP4_NONCE_LEN];
    uint8_t  payload[EXP4_MAX_PAYLOAD_LEN];
    uint16_t payload_len;
    uint8_t  auth_tag[EXP4_AUTH_TAG_LEN];
} Exp4Packet;

// CRC-16/CCITT-FALSE (poly 0x1021, init 0xFFFF) -- matches
// fog/protocol/crc.py's crc16_ccitt() exactly (same bit-serial algorithm,
// no reflection).
static inline uint16_t exp4_crc16_ccitt(const uint8_t *data, size_t len) {
    uint16_t crc = 0xFFFF;
    for (size_t i = 0; i < len; i++) {
        crc ^= (uint16_t)data[i] << 8;
        for (int bit = 0; bit < 8; bit++) {
            if (crc & 0x8000) {
                crc = (uint16_t)((crc << 1) ^ 0x1021);
            } else {
                crc = (uint16_t)(crc << 1);
            }
        }
    }
    return crc;
}

static inline void exp4_put_u16(uint8_t *out, uint16_t v) {
    out[0] = (uint8_t)(v >> 8);
    out[1] = (uint8_t)(v & 0xff);
}

static inline void exp4_put_u32(uint8_t *out, uint32_t v) {
    out[0] = (uint8_t)(v >> 24);
    out[1] = (uint8_t)(v >> 16);
    out[2] = (uint8_t)(v >> 8);
    out[3] = (uint8_t)(v & 0xff);
}

// Serializes ``pkt`` into ``out`` (caller-provided buffer, at least
// exp4_packet_wire_len(pkt) bytes) and returns the total length written.
// rssi/snr are encoded as 0 (0x0000) -- see this header's file comment.
static inline size_t exp4_packet_serialize(const Exp4Packet *pkt, uint8_t *out, size_t out_cap) {
    size_t header_len = 1 + 2 + 1 + 1 + 4 + 4 + EXP4_NONCE_LEN + 2 + 2 + 2; // pre-payload fixed fields
    size_t total = header_len + pkt->payload_len + EXP4_AUTH_TAG_LEN + 2;   // + auth_tag + crc16
    if (out_cap < total) return 0;

    uint8_t *p = out;
    *p++ = pkt->version;
    exp4_put_u16(p, pkt->node_id); p += 2;
    *p++ = pkt->packet_type;
    *p++ = pkt->auth_level;
    exp4_put_u32(p, pkt->timestamp); p += 4;
    exp4_put_u32(p, pkt->sequence_number); p += 4;
    memcpy(p, pkt->nonce, EXP4_NONCE_LEN); p += EXP4_NONCE_LEN;
    exp4_put_u16(p, 0); p += 2; // rssi -- receiving radio fills this in, not the sender
    exp4_put_u16(p, 0); p += 2; // snr  -- ditto
    exp4_put_u16(p, pkt->payload_len); p += 2;
    memcpy(p, pkt->payload, pkt->payload_len); p += pkt->payload_len;
    memcpy(p, pkt->auth_tag, EXP4_AUTH_TAG_LEN); p += EXP4_AUTH_TAG_LEN;

    uint16_t crc = exp4_crc16_ccitt(out, (size_t)(p - out));
    exp4_put_u16(p, crc); p += 2;

    return (size_t)(p - out);
}

#endif /* EXP4_PACKET_H_ */
