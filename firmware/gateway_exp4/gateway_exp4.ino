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

#include "Arduino.h"
#include <SPI.h>
#include <RadioLib.h>

#include "forwarder.h"

// ---- LoRa: optional, same convention as every other sketch in this repo.
// Flip to 1 on a bench with sender_exp4 + gateway_exp4 both flashed and the
// fog PC connected to gateway_exp4's USB serial.
#define ENABLE_LORA 1

#define RF_FREQUENCY                865000000
#define TX_OUTPUT_POWER             14
#define LORA_BANDWIDTH              0
#define LORA_SPREADING_FACTOR       9
#define LORA_CODINGRATE             1
#define LORA_PREAMBLE_LENGTH        8
#define LORA_SYMBOL_TIMEOUT         12
#define LORA_FIX_LENGTH_PAYLOAD_ON  false
#define LORA_IQ_INVERSION_ON        false

// ---- Minimal shim reproducing the handful of Semtech-style "Radio.*"/
// "RadioEvents_t" calls this file makes, so the relay logic below is
// unchanged from the "Heltec ESP32 Dev-Boards"-based version. That
// library's precompiled SX1262 driver never delivered a DIO1 RX-done
// interrupt to OnRxDone on this exact board -- confirmed across two
// Arduino-ESP32 core versions, two library versions, and even Heltec's own
// unmodified example sketch, all identical failures -- so the radio layer
// moved to RadioLib (source-based, not a precompiled per-chip archive).
//
// Heltec WiFi LoRa 32 V3 SX1262 pinout, from the vendor library's own
// driver/board-config.h (WIFI_LORA_32_V3 branch): NSS=8, DIO1=14, RESET=12,
// BUSY=13, SCK=9, MISO=11, MOSI=10.
#define LORA_PIN_NSS   8
#define LORA_PIN_DIO1  14
#define LORA_PIN_RST   12
#define LORA_PIN_BUSY  13
#define LORA_PIN_SCK   9
#define LORA_PIN_MISO  11
#define LORA_PIN_MOSI  10

typedef struct {
    void (*TxDone)(void);
    void (*TxTimeout)(void);
    void (*RxDone)(uint8_t *payload, uint16_t size, int16_t rssi, int8_t snr);
} RadioEvents_t;

static SX1262 radiolib_sx1262 = new Module(LORA_PIN_NSS, LORA_PIN_DIO1, LORA_PIN_RST, LORA_PIN_BUSY);
static volatile bool radiolib_rx_flag = false;
static void radiolib_on_dio1() { radiolib_rx_flag = true; }

static float radiolib_bw_khz(uint32_t bwIndex) {
    switch (bwIndex) { case 1: return 250.0f; case 2: return 500.0f; default: return 125.0f; }
}

class RadioShimClass {
public:
    RadioEvents_t *events = nullptr;
    void Init(RadioEvents_t *ev) { events = ev; }
    void Send(uint8_t *data, size_t len) {
        // Crystal-oscillator standby (not the default fast-RC one) so the
        // TCXO/XOSC is locked before TX -- the gateway replies almost
        // immediately after RX (far less settling time than the sender,
        // which idles 5-15s between its own transmissions), so a frequency
        // error here specifically on the gateway's downlink is plausible.
        radiolib_sx1262.standby(RADIOLIB_SX126X_STANDBY_XOSC);
        int status = radiolib_sx1262.transmit(data, len);
        if (status == RADIOLIB_ERR_NONE) { if (events && events->TxDone) events->TxDone(); }
        else { if (events && events->TxTimeout) events->TxTimeout(); }
    }
    void Rx(uint32_t) {
        radiolib_rx_flag = false;
        radiolib_sx1262.setDio1Action(radiolib_on_dio1);
        radiolib_sx1262.startReceive();
    }
    void Sleep() { radiolib_sx1262.standby(); }
    void IrqProcess() {
        if (!radiolib_rx_flag) return;
        radiolib_rx_flag = false;
        static uint8_t rxbuf[256];
        int len = radiolib_sx1262.getPacketLength();
        if (len <= 0 || len > (int)sizeof(rxbuf)) { radiolib_sx1262.startReceive(); return; }
        int status = radiolib_sx1262.readData(rxbuf, len);
        radiolib_sx1262.startReceive();
        if (status == RADIOLIB_ERR_NONE && events && events->RxDone) {
            events->RxDone(rxbuf, (uint16_t)len,
                            (int16_t)radiolib_sx1262.getRSSI(), (int8_t)radiolib_sx1262.getSNR());
        }
    }
} Radio;

static void radiolib_begin(uint32_t freqHz, uint32_t bwIndex, uint8_t sf, uint8_t crIndex,
                            int8_t powerDbm, uint16_t preambleLen) {
    SPI.begin(LORA_PIN_SCK, LORA_PIN_MISO, LORA_PIN_MOSI, LORA_PIN_NSS);
    int status = radiolib_sx1262.begin(freqHz / 1000000.0f, radiolib_bw_khz(bwIndex), sf, crIndex + 4,
                                        RADIOLIB_SX126X_SYNC_WORD_PRIVATE, powerDbm, preambleLen);
    if (status != RADIOLIB_ERR_NONE) {
        Serial.printf("RadioLib init failed, code %d\n", status);
    }
    radiolib_sx1262.setCRC(true);
    radiolib_sx1262.invertIQ(false);
}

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
#define GW_DEBUG_RX_PIN  -1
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
    Serial.printf("RX EVENT size=%u rssi=%d snr=%d\n",
                  (unsigned)size, rssi, snr);

    if (size > EXP4_GW_BUFFER_SIZE)
        size = EXP4_GW_BUFFER_SIZE;

    memcpy(lora_rx_buf, payload, size);

    lora_rx_len = size;
    last_rx_rssi = rssi;
    last_rx_snr = snr;

    lora_rx_done = true;

    Radio.Rx(0);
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
    uint8_t ack_buffer[128];
    reply.toCharArray((char *)ack_buffer, sizeof(ack_buffer));
    Radio.Send(ack_buffer, strlen((char *)ack_buffer));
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

#if ENABLE_LORA

    RadioEvents.TxDone = OnTxDone;
    RadioEvents.TxTimeout = OnTxTimeout;
    RadioEvents.RxDone = OnRxDone;

    Radio.Init(&RadioEvents);
    radiolib_begin(RF_FREQUENCY, LORA_BANDWIDTH, LORA_SPREADING_FACTOR, LORA_CODINGRATE,
                   TX_OUTPUT_POWER, LORA_PREAMBLE_LENGTH);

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
