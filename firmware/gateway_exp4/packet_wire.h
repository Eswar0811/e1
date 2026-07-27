/*
 * Fixed byte offsets into an EH-CLAP v3 wire frame that the gateway needs
 * to patch, plus the same CRC-16/CCITT-FALSE the frame's trailer uses.
 * Deliberately NOT a copy of the full Exp4Packet struct/encoder
 * (firmware/shared/ehclap_protocol/packet.h) -- the gateway never parses
 * packet_type/auth_level/payload or makes any authentication decision (per
 * the brief, "Gateway only forwards packets"), so it only needs enough of
 * the layout to overwrite rssi/snr and refresh crc16, exactly
 * experiment4.gateway.Gateway.forward()'s software-only behavior:
 *
 *   version(1) node_id(2) packet_type(1) auth_level(1) timestamp(4)
 *   sequence_number(4) nonce(8) rssi(2,signed) snr(2,signed)
 *   payload_length(2) payload(N) auth_tag(16) crc16(2)
 *
 * See fog/protocol/packet.py for the authoritative definition this mirrors.
 */
#ifndef EXP4_GW_PACKET_WIRE_H_
#define EXP4_GW_PACKET_WIRE_H_

#include <stdint.h>
#include <stddef.h>

#define EXP4_WIRE_OFFSET_RSSI        21  // int16, dBm * 10
#define EXP4_WIRE_OFFSET_SNR         23  // int16, dB * 10
#define EXP4_WIRE_OFFSET_PAYLOAD_LEN 25  // uint16
#define EXP4_WIRE_HEADER_LEN         27  // bytes before payload
#define EXP4_WIRE_AUTH_TAG_LEN       16
#define EXP4_WIRE_CRC_LEN            2
#define EXP4_WIRE_MIN_FRAME_LEN      (EXP4_WIRE_HEADER_LEN + EXP4_WIRE_AUTH_TAG_LEN + EXP4_WIRE_CRC_LEN)

// CRC-16/CCITT-FALSE (poly 0x1021, init 0xFFFF) -- matches
// fog/protocol/crc.py's crc16_ccitt() exactly.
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

static inline uint16_t exp4_get_u16(const uint8_t *p) {
    return (uint16_t)(((uint16_t)p[0] << 8) | p[1]);
}

static inline void exp4_put_u16(uint8_t *p, uint16_t v) {
    p[0] = (uint8_t)(v >> 8);
    p[1] = (uint8_t)(v & 0xff);
}

static inline void exp4_put_i16(uint8_t *p, int16_t v) {
    exp4_put_u16(p, (uint16_t)v);
}

#endif /* EXP4_GW_PACKET_WIRE_H_ */
