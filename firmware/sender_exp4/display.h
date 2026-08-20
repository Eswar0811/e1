/*
 * Experiment 4 hardware-validation OLED + serial console rendering.
 *
 * Pure presentation: every value here is read off state the rest of the
 * firmware (packet.cpp, sender_exp4.ino) already computed or received --
 * nothing in this file touches the protocol, authentication, or replay
 * logic.
 */
#ifndef EXP4_DISPLAY_H_
#define EXP4_DISPLAY_H_

#include <stddef.h>
#include <stdint.h>

// OLED support needs a driver library (e.g. the Heltec board package's
// HT_SSD1306Wire.h) that this project no longer depends on now that the
// radio layer moved to RadioLib -- see sender_exp4.ino's RadioLib shim
// comment. Off by default; a future re-enable needs both ENABLE_OLED in
// sender_exp4.ino and an OLED driver dependency back in platformio.ini.
#ifndef EXP4_DISPLAY_HAS_OLED
#define EXP4_DISPLAY_HAS_OLED 0
#endif

#if EXP4_DISPLAY_HAS_OLED
#include "HT_SSD1306Wire.h"
#endif

// Everything the spec's serial console block / OLED / CSV log need for one
// transmission's outcome. ack_valid == false means no reply was received
// this round (radio disabled, timeout, or the frame was lost) -- ack_nack/
// decision/rssi/snr are then rendered as "N/A".
struct Exp4DisplayInfo {
    uint16_t node_id;
    float    battery_voltage_v;
    float    harvest_voltage_v;
    float    harvest_current_a;
    float    power_w;        // state.last_power_w -- the same reading the telemetry payload carries
    float    energy_mj;      // cumulative since boot (Power_W * dt_ms, read_ina219_averaged())
    bool     puf_valid;      // state.puf_key_valid
    uint8_t  retry_count;    // ACK retries used for this transmission (0..MAX_ACK_RETRIES)
    const char *auth_mode;   // "FULL" / "NORMAL" / "LIGHT"
    const char *tx_kind;     // "NORMAL" / "REPLAY" / "FORGED" / "TAMPERED"
    uint32_t packet_number;  // this sender's own send-attempt counter
    uint32_t sequence_number;

    bool        ack_valid;
    const char *ack_nack;    // "ACK" / "NACK" / "N/A"
    const char *decision;    // "AUTH_SUCCESS" / "AUTH_REPLAY" / ... / "N/A"
    float       latency_ms;
    float       rssi_dbm;
    float       snr_db;
};

#if EXP4_DISPLAY_HAS_OLED
void exp4_oled_splash(SSD1306Wire *oled, const char *line1, const char *line2);
void exp4_oled_update(SSD1306Wire *oled, const Exp4DisplayInfo &info);
#endif

// The spec's full serial console block -- printed after every transmission.
void exp4_print_console_block(const Exp4DisplayInfo &info);

// Short form for the `status` serial command.
void exp4_print_status_block(const Exp4DisplayInfo &info);

// CSV-compatible logging line -- one row per transmission, matching the
// spec's "Logging" section field list.
void exp4_print_csv_line(const Exp4DisplayInfo &info);

// Decodes a received response frame's packet_type + payload
// (fog.protocol.ack.AckGenerator's >IB: original_sequence_number,
// auth_result) into display strings, per fog.protocol.enums.PacketType /
// AuthResult -- unmodified, just named here for firmware-side rendering.
void exp4_decode_ack(const uint8_t *frame, size_t frame_len, const char **ack_nack_out, const char **decision_out);

#endif /* EXP4_DISPLAY_H_ */
