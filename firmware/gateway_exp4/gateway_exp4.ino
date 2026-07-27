/*
 * EH-CLAP v3 -- Experiment 4 hardware-validation GATEWAY firmware.
 *
 * Board: Heltec WiFi LoRa 32 V3 (ESP32-S3 + SX1262), no INA219/PUF/OLED
 * needed -- the gateway is a dumb relay, per the brief: "Gateway only
 * forwards packets. No authentication decisions."
 *
 * Path:  sender_exp4 --LoRa--> gateway_exp4 --USB serial--> fog (PC)
 *        sender_exp4 <--LoRa-- gateway_exp4 <--USB serial-- fog (PC)
 *
 * On receiving a frame over LoRa, this firmware does exactly what
 * experiment4.gateway.Gateway.forward() does in software: measures this
 * hop's RSSI/SNR, overwrites the frame's rssi/snr fields with them,
 * refreshes crc16 (a hop-local check that covers rssi/snr -- see
 * fog/protocol/packet.py's wire-layout docstring), and relays the frame
 * on, completely opaque to packet_type/auth_level/payload. It never parses
 * enough of the frame to make -- or even see -- an authentication
 * decision; only the fog's unmodified fog.core.processor.PacketProcessor /
 * experiment4.auth_engine.Experiment4AuthEngine do that.
 *
 * The USB-serial link to the fog carries the line-based text protocol
 * fog/fog.py expects: an uplink frame is sent as `Message : <payload>\n`
 * and the fog replies with a single `DECISION,node_id,seq,reason\n` line
 * (see fog.py's send_response()). fog.py already tolerates other lines
 * interleaved on the same connection (it only acts on lines starting with
 * "Message : ", "RSSI", "SNR", or "Length", printing anything else), so
 * boot/debug logging (GW_DEBUG_ENABLED below) is safe to leave on this
 * same Serial rather than requiring a second UART.
 *
 * NOT compiled or flashed against real hardware in this environment (no
 * Arduino toolchain available) -- verify on your bench, in particular the
 * debug-UART pin assignment below against your actual wiring. See
 * README.md in this directory.
 */

#include "LoRaWan_APP.h"
#include "Arduino.h"

#include "forwarder.h"

// ---- LoRa: optional, same convention as every other sketch in this repo.
// Flip to 1 on a bench with sender_exp4 + gateway_exp4 both flashed and the
// fog PC connected to gateway_exp4's USB serial.
#define ENABLE_LORA 1

#define RF_FREQUENCY                915000000
#define TX_OUTPUT_POWER             5
#define LORA_BANDWIDTH              0
#define LORA_SPREADING_FACTOR       7
#define LORA_CODINGRATE             1
#define LORA_PREAMBLE_LENGTH        8
#define LORA_SYMBOL_TIMEOUT         0
#define LORA_FIX_LENGTH_PAYLOAD_ON  false
#define LORA_IQ_INVERSION_ON        false


#define FOG_REPLY_TIMEOUT_MS  2000  // how long to wait for the fog's ACK/NACK before giving up on relaying one back

#define FW_VERSION "1.0.0"
#ifndef GIT_HASH
#define GIT_HASH "unknown"
#endif

// ---- optional human-readable debug logging on a second UART -- NEVER on
// the USB `Serial` used for the binary fog link. Adjust pins to match
// whatever's free on your wiring before enabling; disabled by default so a
// bare bench bring-up (LoRa off, fog not connected) still boots cleanly.
#define GW_DEBUG_ENABLED 1
#define GW_DEBUG_RX_PIN  18
#define GW_DEBUG_TX_PIN  17
#define GW_LOG(...) Serial.printf(__VA_ARGS__)

static volatile bool lora_rx_done = false;
static uint8_t lora_rx_buf[EXP4_GW_BUFFER_SIZE];
static size_t lora_rx_len = 0;
static int16_t last_rx_rssi = 0;
static int8_t  last_rx_snr = 0;
static RadioEvents_t RadioEvents;

static void process_uplink_frame(uint8_t *frame, size_t frame_len, int16_t rssi_dbm, int8_t snr_db);

#if ENABLE_LORA
void OnTxDone(void) {
    GW_LOG("TX done -- relayed reply, resuming RX\n");
    Radio.Rx(0); // continuous RX -- relaying a reply parks the radio in TX, so re-arm listening
}
void OnTxTimeout(void) {
    Radio.Sleep();
    GW_LOG("WARN TX timeout relaying reply\n");
    Radio.Rx(0);

}
void OnRxDone(uint8_t *payload,
              uint16_t size,
              int16_t rssi,
              int8_t snr)
{
    if (size > EXP4_GW_BUFFER_SIZE)
        size = EXP4_GW_BUFFER_SIZE;

    memcpy(lora_rx_buf, payload, size);

    lora_rx_len = size;
    last_rx_rssi = rssi;
    last_rx_snr = snr;

    lora_rx_done = true;
}
#endif


// One uplink frame's worth of work: annotate link quality, hand it to the
// fog as a "Message : <payload>" text line, and relay back whatever (if
// anything) the fog replies with within FOG_REPLY_TIMEOUT_MS.
static void process_uplink_frame(uint8_t *frame, size_t frame_len, int16_t rssi_dbm, int8_t snr_db) {
    if (!exp4_gateway_annotate_link_quality(frame, frame_len, rssi_dbm, snr_db)) {
        GW_LOG("WARN dropped undersized frame (%u bytes)\n", (unsigned)frame_len);
        return;

    }

    GW_LOG("uplink: %u bytes, rssi=%d snr=%d\n", (unsigned)frame_len, rssi_dbm, snr_db);

    Serial.print("Message : ");
    Serial.write(frame, frame_len);
    Serial.println();

    // fog.py replies with one "DECISION,node_id,seq,reason\n" line -- wait
    // up to FOG_REPLY_TIMEOUT_MS for it (Serial.setTimeout() in setup()).
    String reply = Serial.readStringUntil('\n');
    reply.trim();
    if (reply.length() == 0) {
        GW_LOG("WARN no fog reply within %lu ms\n", (unsigned long)FOG_REPLY_TIMEOUT_MS);
        return;
    }
    GW_LOG("downlink: %s\n", reply.c_str());
#if ENABLE_LORA
    Radio.Send((uint8_t *)reply.c_str(), reply.length());
#endif


}


void setup()
{
    Serial.begin(115200);
    Serial.setTimeout(FOG_REPLY_TIMEOUT_MS);

#if GW_DEBUG_ENABLED
    Serial1.begin(115200, SERIAL_8N1,
                  GW_DEBUG_RX_PIN,
                  GW_DEBUG_TX_PIN);
#endif

    Mcu.begin(HELTEC_BOARD, SLOW_CLK_TPYE);

#if ENABLE_LORA

    RadioEvents.TxDone = OnTxDone;
    RadioEvents.TxTimeout = OnTxTimeout;
    RadioEvents.RxDone = OnRxDone;

    Radio.Init(&RadioEvents);

    Radio.SetChannel(RF_FREQUENCY);

    Radio.SetTxConfig(
        MODEM_LORA,
        TX_OUTPUT_POWER,
        0,
        LORA_BANDWIDTH,
        LORA_SPREADING_FACTOR,
        LORA_CODINGRATE,
        LORA_PREAMBLE_LENGTH,
        LORA_FIX_LENGTH_PAYLOAD_ON,
        true,
        0,
        0,
        LORA_IQ_INVERSION_ON,
        3000);

    Radio.SetRxConfig(
        MODEM_LORA,
        LORA_BANDWIDTH,
        LORA_SPREADING_FACTOR,
        LORA_CODINGRATE,
        0,
        LORA_PREAMBLE_LENGTH,
        LORA_SYMBOL_TIMEOUT,
        LORA_FIX_LENGTH_PAYLOAD_ON,
        0,
        true,
        0,
        0,
        LORA_IQ_INVERSION_ON,
        true);

    Radio.Rx(0);

#endif

    GW_LOG("Gateway started\n");
}

void loop() {
#if ENABLE_LORA
    Radio.IrqProcess();
    if (lora_rx_done) {
        lora_rx_done = false;
        process_uplink_frame(lora_rx_buf, lora_rx_len, last_rx_rssi, last_rx_snr);
    }
#endif
}
