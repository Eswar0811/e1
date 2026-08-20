#include "display.h"

#include <Arduino.h>

// fog.protocol.enums.PacketType (fog/protocol/enums.py) -- unmodified.
#define PKT_ACK             0x02
#define PKT_NACK            0x03
#define PKT_RETRY           0x04
#define PKT_AUTH_FAILURE    0x05
#define PKT_REPLAY_DETECTED 0x06
#define PKT_BAD_CRC         0x07
#define PKT_INVALID_PACKET  0x08

// fog.protocol.enums.AuthResult (fog/protocol/enums.py) -- unmodified.
static const char *auth_result_name(uint8_t v) {
    switch (v) {
        case 0: return "AUTH_SUCCESS";
        case 1: return "AUTH_FAIL";
        case 2: return "AUTH_TIMEOUT";
        case 3: return "AUTH_REPLAY";
        case 4: return "AUTH_INVALID_KEY";
        case 5: return "AUTH_BAD_PACKET";
        case 6: return "AUTH_BAD_NONCE";
        case 7: return "AUTH_BAD_SEQUENCE";
        default: return "AUTH_UNKNOWN";
    }
}

static const char *packet_type_name(uint8_t v) {
    switch (v) {
        case PKT_ACK: return "ACK";
        case PKT_NACK: return "NACK";
        case PKT_RETRY: return "RETRY";
        case PKT_AUTH_FAILURE: return "AUTH_FAILURE";
        case PKT_REPLAY_DETECTED: return "REPLAY_DETECTED";
        case PKT_BAD_CRC: return "BAD_CRC";
        case PKT_INVALID_PACKET: return "INVALID_PACKET";
        default: return "UNKNOWN";
    }
}

void exp4_decode_ack(const uint8_t *frame, size_t frame_len, const char **ack_nack_out, const char **decision_out) {
    // Wire layout (exp4_wire.h): ... packet_type at byte 3 ...
    // payload_length at bytes [25,26], payload from byte 27.
    // fog.protocol.ack.AckGenerator.generate() payload is struct(">IB"):
    // original_sequence_number(4) + auth_result(1) -- 5 bytes.
    if (frame_len < 27 + 5) {
        *ack_nack_out = "N/A";
        *decision_out = "N/A";
        return;
    }
    uint8_t packet_type = frame[3];
    *ack_nack_out = (packet_type == PKT_ACK) ? "ACK" : "NACK";

    if (packet_type == PKT_BAD_CRC) {
        *decision_out = "BAD_CRC";
        return;
    }
    uint8_t auth_result = frame[27 + 4]; // skip original_sequence_number(4)
    *decision_out = auth_result_name(auth_result);
    (void)packet_type_name; // kept for future use / debugging by name
}

#if EXP4_DISPLAY_HAS_OLED
void exp4_oled_splash(SSD1306Wire *oled, const char *line1, const char *line2) {
    oled->clear();
    oled->setFont(ArialMT_Plain_10);
    oled->drawString(0, 0, "EH-CLAP");
    oled->drawString(0, 15, line1);
    oled->drawString(0, 30, line2);
    oled->display();
}

// Spec's OLED layout: EH-CLAP / FULL-NORMAL-LIGHT / Packet / Battery / RSSI / ACK-NACK.
void exp4_oled_update(SSD1306Wire *oled, const Exp4DisplayInfo &info) {
    oled->clear();
    oled->setFont(ArialMT_Plain_10);
    oled->drawString(0, 0,  "EH-CLAP Exp-4 " + String(info.auth_mode));
    oled->drawString(0, 12, "Pkt #" + String(info.packet_number) + " seq " + String(info.sequence_number) + " " + String(info.tx_kind));
    oled->drawString(0, 24, "Batt: " + String(info.battery_voltage_v, 2) + " V");
    oled->drawString(0, 36, "RSSI: " + (info.ack_valid ? String(info.rssi_dbm, 1) + " dBm" : String("N/A")));
    oled->drawString(0, 48, String(info.ack_valid ? info.ack_nack : "N/A") + " " + String(info.ack_valid ? info.decision : ""));
    oled->display();
}
#endif

void exp4_print_console_block(const Exp4DisplayInfo &info) {
    Serial.println("=========================");
    Serial.println("EH-CLAP EXPERIMENT 4");
    Serial.println("=========================");
    Serial.printf("Node ID              : %u\n", info.node_id);
    Serial.printf("Battery Voltage      : %.3f V\n", info.battery_voltage_v);
    Serial.printf("Harvest Voltage      : %.3f V\n", info.harvest_voltage_v);
    Serial.printf("Harvest Current      : %.6f A\n", info.harvest_current_a);
    Serial.printf("Power                : %.3f W\n", info.power_w);
    Serial.printf("Cumulative Energy    : %.2f mJ\n", info.energy_mj);
    Serial.printf("PUF                  : %s\n", info.puf_valid ? "VALID" : "INVALID");
    Serial.printf("Retries              : %u\n", info.retry_count);
    Serial.printf("Authentication Mode  : %s\n", info.auth_mode);
    Serial.printf("Packet Number        : %lu (%s)\n", (unsigned long)info.packet_number, info.tx_kind);
    Serial.printf("Sequence Number      : %lu\n", (unsigned long)info.sequence_number);
    Serial.printf("ACK/NACK             : %s\n", info.ack_valid ? info.ack_nack : "N/A");
    Serial.printf("Decision             : %s\n", info.ack_valid ? info.decision : "N/A");
    if (info.ack_valid) {
        Serial.printf("Latency              : %.1f ms\n", info.latency_ms);
        Serial.printf("RSSI                 : %.1f dBm\n", info.rssi_dbm);
        Serial.printf("SNR                  : %.1f dB\n", info.snr_db);
    } else {
        Serial.println("Latency              : N/A");
        Serial.println("RSSI                 : N/A");
        Serial.println("SNR                  : N/A");
    }
    Serial.println();
}

void exp4_print_status_block(const Exp4DisplayInfo &info) {
    Serial.println("-- status --");
    Serial.printf("Battery              : %.3f V\n", info.battery_voltage_v);
    Serial.printf("Harvest              : %.3f V / %.6f A\n", info.harvest_voltage_v, info.harvest_current_a);
    Serial.printf("Authentication Mode  : %s\n", info.auth_mode);
    Serial.printf("Packet Count         : %lu\n", (unsigned long)info.packet_number);
    Serial.println("------------");
}

void exp4_print_csv_line(const Exp4DisplayInfo &info) {
    // CSV-compatible logging line:
    // Packet,PUF,Mode,ACK/NACK,Decision,Retries,Latency,Voltage,Current,Power,Energy,RSSI,SNR
    Serial.printf(
        "CSV,%lu,%s,%s,%s,%s,%s,%u,%.4f,%.3f,%.6f,%.3f,%.2f,%s,%s\n",
        (unsigned long)info.sequence_number,
        info.puf_valid ? "VALID" : "INVALID",
        info.auth_mode,
        info.tx_kind,
        info.ack_valid ? info.ack_nack : "N/A",
        info.ack_valid ? info.decision : "N/A",
        info.retry_count,
        info.ack_valid ? info.latency_ms : -1.0f,
        info.battery_voltage_v,
        info.harvest_current_a,
        info.power_w,
        info.energy_mj,
        info.ack_valid ? String(info.rssi_dbm, 1).c_str() : "N/A",
        info.ack_valid ? String(info.snr_db, 1).c_str() : "N/A"
    );
}
