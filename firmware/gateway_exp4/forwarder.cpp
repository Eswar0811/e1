#include "forwarder.h"

#include <Arduino.h>

#include "packet_wire.h"

bool exp4_gateway_annotate_link_quality(uint8_t *frame, size_t frame_len, int16_t rssi_dbm, int8_t snr_db) {
    if (frame_len < EXP4_WIRE_MIN_FRAME_LEN) return false;

    exp4_put_i16(frame + EXP4_WIRE_OFFSET_RSSI, (int16_t)(rssi_dbm * 10));
    exp4_put_i16(frame + EXP4_WIRE_OFFSET_SNR, (int16_t)(snr_db * 10));

    uint16_t crc = exp4_crc16_ccitt(frame, frame_len - EXP4_WIRE_CRC_LEN);
    exp4_put_u16(frame + frame_len - EXP4_WIRE_CRC_LEN, crc);
    return true;
}
