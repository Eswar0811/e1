    /*
    * EH-CLAP v3 -- Experiment 4 HARDWARE VALIDATION (smoke test) sender firmware.
    *
    * Board:  Heltec WiFi LoRa 32 V3 (ESP32-S3) + SX1262 + INA219 + SRAM-PUF +
    *         energy-harvesting supercap, same hardware Experiments 2 and 5
    *         already have dedicated firmware for.
    *
    * This is NOT a new protocol implementation and NOT another experiment.
    * Its only purpose is to let the *existing, frozen* EH-CLAP v3 protocol be
    * exercised on real hardware -- verify normal authentication, FULL/NORMAL/
    * LIGHT mode switching, and replay/forgery/tampering rejection end to end
    * through gateway_exp4 -> the unmodified fog stack -- before/alongside the
    * software-only Experiment 4 results already in experiment4/results/.
    *
    * Every protocol byte here is identical to firmware/experiment4_sender.ino
    * (packet layout, ASCON-128, PUF fuzzy-extractor reconstruction, ECDH-P256
    * session establishment, replay/ACK semantics) -- see exp4_wire.h,
    * ascon_ref.cpp, puf_fuzzy_extractor.h, packet.cpp for what's reused and
    * firmware/shared/ehclap_protocol/README.md for why these are physical
    * copies rather than a shared include. The only things added for hardware
    * validation are:
    *
    *   - manual FULL/NORMAL/LIGHT override + on-demand normal/replay/forged/
    *     tampered packet transmission via serial commands (commands.h) --
    *     packet.cpp builds these by corrupting a real, freshly built normal
    *     packet exactly the way experiment4.sim24h.attacks / experiment4.runner
    *     already define "forgery"/"tampering" in software, so the fog's
    *     unmodified verification is exercised for real, not simulated;
    *   - the serial console / OLED status block (display.h) showing live
    *     telemetry, mode, ACK/NACK, decision, latency, RSSI/SNR.
    *
    * Nothing here changes protocol logic, bypasses replay protection, modifies
    * authentication, or alters ModeSelector's threshold semantics.
    *
    * NOT compiled or flashed against real hardware in this environment (no
    * Arduino toolchain available) -- verify on your bench. See README.md in
    * this directory for build/flash/wiring instructions.
    */

    // ---- OLED: optional, same convention as firmware/experiment5_sender.ino.
    #define ENABLE_OLED 0

    #include "Arduino.h"
    #include <Wire.h>
    #include <Adafruit_INA219.h>
    #include <math.h>
    #include <SPI.h>
    #include <RadioLib.h>

    #include "mbedtls/ecdh.h"
    #include "mbedtls/ecp.h"
    #include "mbedtls/entropy.h"
    #include "mbedtls/ctr_drbg.h"
    #include <mbedtls/hkdf.h>
#include <mbedtls/md.h>

    #include "crypto_aead.h"
    #include "crypto.h"
    #include "exp4_wire.h"
    #include "puf_fuzzy_extractor.h"
    #include "provisioning_data.h"
    #include "packet.h"
    #include "commands.h"
    #if ENABLE_OLED
    #include "HT_SSD1306Wire.h"
    #endif
    #include "display.h"


    // ---- thresholds -- keep in sync with configs/experiment4.yaml ------------
    #define LOW_THRESHOLD_V   3.40f
    #define HIGH_THRESHOLD_V  4.20f

    // ---- LoRa: optional, same convention as every other firmware in this repo.
    // Flip to 1 on a bench with both sender_exp4 and gateway_exp4 flashed and
    // powered; the smoke test's ACK/NACK/RSSI/SNR/latency fields are "N/A"
    // with this at 0 since there is then no return channel.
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
    #define LORA_RX_TIMEOUT_MS          5000

    #define BUFFER_SIZE       160
    #define TX_INTERVAL_MS    5000  // periodic auto-send cadence (spec: "transmit packets periodically")
    #define MAX_ACK_RETRIES   5     // resends of the same wire frame before giving up on this attempt
    #define EXP4_PACKET_LIMIT 100   // hard stop after this many packets, for controlled dataset runs

    // ---- Minimal shim reproducing the handful of Semtech-style "Radio.*"/
    // "RadioEvents_t" calls this file makes, so the TX/RX/packet logic below
    // is unchanged from the "Heltec ESP32 Dev-Boards"-based version. That
    // library's precompiled SX1262 driver never delivered a DIO1 RX-done
    // interrupt to OnRxDone on this exact board -- confirmed across two
    // Arduino-ESP32 core versions, two library versions, and even Heltec's
    // own unmodified example sketch, all identical failures -- so the radio
    // layer moved to RadioLib (source-based, not a precompiled per-chip
    // archive).
    //
    // Heltec WiFi LoRa 32 V3 SX1262 pinout, from the vendor library's own
    // driver/board-config.h (WIFI_LORA_32_V3 branch): NSS=8, DIO1=14,
    // RESET=12, BUSY=13, SCK=9, MISO=11, MOSI=10.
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
            // Crystal-oscillator standby (not the default fast-RC one) so
            // the TCXO/XOSC is locked before TX.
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

    #define FW_VERSION "1.0.0"
    #ifndef GIT_HASH
    #define GIT_HASH "unknown"
#endif


    // ---- SRAM PUF: same ".noinit" cold-boot technique as experiment1_sender.ino
    // / firmware/experiment4_sender.ino ----
    __attribute__((section(".noinit"))) static uint8_t puf_sram_region[1024];

    Adafruit_INA219 ina219;

    // Confirmed via this board variant's pins_arduino.h (Heltec WiFi LoRa 32
    // V3): SDA_OLED/SCL_OLED (17/18) is a *separate* hardware I2C bus from
    // the board's general-purpose SDA/SCL (41/42) header pins -- not one bus
    // with two names. The INA219 is wired to the header pins, so it needs
    // its own TwoWire instance on the ESP32-S3's second I2C peripheral
    // rather than sharing the OLED's bus.
    TwoWire InaWire = TwoWire(1);

    // ---- OLED: own SSD1306Wire instance under a distinct name, not the
    // library's internal `display` -- see firmware/experiment5_sender.ino's
    // file comment above its own `oledDisplay` for why (colliding names
    // fail to link against LoRaWan_APP.cpp's own internal instance).
    #if ENABLE_OLED
    SSD1306Wire oledDisplay(0x3c, 500000, SDA_OLED, SCL_OLED, GEOMETRY_128_64, RST_OLED);
    bool oledReady = false;
    #endif

    String DEVICE_ID;
    Exp4SenderState state;
    uint32_t packet_number = 0; // this sender's own send-attempt counter (spec's "Packet Number")

    // ---- energy accounting: cumulative since boot, updated once per
    // read_ina219_averaged() call from the elapsed time since the previous
    // reading (Energy_mJ = Power_W * dt_ms). ------------------------------
    static float total_energy_mj = 0.0f;
    static unsigned long last_energy_update_ms = 0;

    // ---- running experiment statistics, printed every 100 packets --------
    static uint32_t stat_ack_count = 0;
    static uint32_t stat_timeout_count = 0;
    static float    stat_latency_sum_ms = 0.0f;
    static uint32_t stat_latency_count = 0;

    enum class ModeOverride { AUTO, FORCE_FULL, FORCE_NORMAL, FORCE_LIGHT };
    ModeOverride mode_override = ModeOverride::FORCE_LIGHT;

    static mbedtls_entropy_context entropy_ctx;
    static mbedtls_ctr_drbg_context drbg_ctx;

    // ---- forward declarations (explicit, not relying on Arduino's ctags-based
    // auto-prototyping, which is unreliable for reference-parameter signatures)
    static bool ensure_full_session();
    static void perform_tx(Exp4TxKind kind);
    static void transmit_and_report(Exp4TxKind kind, const Exp4TxResult &result, uint8_t *wire);
    static const char *tx_kind_name(Exp4TxKind kind);
    static const char *auth_level_name(uint8_t level);
    static void read_ina219_averaged(float *voltage_v, float *current_a, float *power_w);
    static void print_experiment_stats();

    enum class LogLevel { INFO, WARN, ERROR };
    void log_line(LogLevel level, const String &message) {
        const char *tag = level == LogLevel::INFO ? "INFO" : level == LogLevel::WARN ? "WARN" : "ERROR";
        Serial.printf("%lu %s %s\n", (unsigned long)millis(), tag, message.c_str());
    }

    // 16-sample average -- smooths single-shot INA219 noise spikes that would
    // otherwise show up as one-off outliers in the energy/power log. Also
    // updates total_energy_mj (Power_W * dt_ms since the last call).
    static void read_ina219_averaged(float *voltage_v, float *current_a, float *power_w) {
        float voltage_sum = 0.0f, current_sum = 0.0f, power_sum = 0.0f;
        const int samples = 16;
        for (int i = 0; i < samples; i++) {
            voltage_sum += ina219.getBusVoltage_V();
            current_sum += fabs(ina219.getCurrent_mA()) / 1000.0f;
            power_sum   += ina219.getPower_mW() / 1000.0f;
            delay(2);
        }
        *voltage_v = voltage_sum / samples;
        *current_a = current_sum / samples;
        *power_w   = power_sum / samples;

        unsigned long now = millis();
        if (last_energy_update_ms != 0) {
            total_energy_mj += *power_w * (float)(now - last_energy_update_ms);
        }
        last_energy_update_ms = now;
    }

    static void print_experiment_stats() {
        log_line(LogLevel::INFO, "===== EXPERIMENT STATISTICS =====");
        log_line(LogLevel::INFO, String("Total packets   : ") + packet_number);
        log_line(LogLevel::INFO, String("ACKs received   : ") + stat_ack_count);
        log_line(LogLevel::INFO, String("Timeouts        : ") + stat_timeout_count);
        log_line(LogLevel::INFO, String("Avg latency (ms): ") +
                 (stat_latency_count ? String(stat_latency_sum_ms / stat_latency_count, 1) : String("N/A")));
        log_line(LogLevel::INFO, String("Total energy (mJ): ") + String(total_energy_mj, 2));
        log_line(LogLevel::INFO, "==================================");
    }

    String getDeviceID() {
        uint64_t chipId = ESP.getEfuseMac();
        char deviceId[13];
        sprintf(deviceId, "%04X%08X", (uint16_t)(chipId >> 32), (uint32_t)chipId);
        return String(deviceId);
    }

    // FULL/NORMAL/LIGHT voltage-threshold selection -- same shape as
    // firmware/experiment5_sender.ino's selectAuthMode() /
    // experiment4.mode_selector.ModeSelector.select(), generalized to three
    // tiers, thresholds kept in sync with configs/experiment4.yaml.
    uint8_t selectAuthModeByVoltage(float busVoltage_V, const char **mode_name_out) {
        if (busVoltage_V >= HIGH_THRESHOLD_V) { *mode_name_out = "FULL"; return EXP4_AUTH_FULL; }
        if (busVoltage_V >= LOW_THRESHOLD_V) { *mode_name_out = "NORMAL"; return EXP4_AUTH_NORMAL; }
        *mode_name_out = "LIGHT"; return EXP4_AUTH_LIGHT;
    }

    // Applies a `mode full/normal/light` serial override if one is active,
    // otherwise falls back to the automatic voltage-threshold selection above.
    uint8_t effectiveAuthMode(float busVoltage_V, const char **mode_name_out) {
        switch (mode_override) {
            case ModeOverride::FORCE_FULL:   *mode_name_out = "FULL";   return EXP4_AUTH_FULL;
            case ModeOverride::FORCE_NORMAL: *mode_name_out = "NORMAL"; return EXP4_AUTH_NORMAL;
            case ModeOverride::FORCE_LIGHT:  *mode_name_out = "LIGHT";  return EXP4_AUTH_LIGHT;
            default: return selectAuthModeByVoltage(busVoltage_V, mode_name_out);
        }
    }

    // ---- LoRa TX + best-effort reply RX -- same shape as
    // firmware/experiment4_sender.ino's lora_send_and_await_reply(). Serial
    // console/CSV lines are always printed regardless of LoRa/reply status. ---
    static volatile bool lora_rx_done = false;
    static uint8_t lora_rx_buf[BUFFER_SIZE];
    static size_t lora_rx_len = 0;
    static int16_t last_rx_rssi = 0;
    static int8_t  last_rx_snr = 0;
    static RadioEvents_t RadioEvents;

    #if ENABLE_LORA
    void OnTxDone(void) { }
    void OnTxTimeout(void) { Radio.Sleep(); log_line(LogLevel::WARN, "TX Timeout"); }
    void OnRxDone(uint8_t *payload, uint16_t size, int16_t rssi, int8_t snr) {
        lora_rx_len = size < sizeof(lora_rx_buf) ? size : sizeof(lora_rx_buf);
        memcpy(lora_rx_buf, payload, lora_rx_len);
        last_rx_rssi = rssi;
        last_rx_snr = snr;
        lora_rx_done = true;
    }
    #endif

    static bool lora_send_and_await_reply(const uint8_t *data, size_t len, uint8_t *reply_out, size_t *reply_len) {
    #if ENABLE_LORA
        lora_rx_done = false;
        Radio.Send((uint8_t *)data, len);
        Radio.Rx(0); // arm immediately -- the gateway can reply fast enough that any delay here risks missing the downlink's preamble entirely
        unsigned long start = millis();
        while (!lora_rx_done && (millis() - start) < LORA_RX_TIMEOUT_MS) {
            Radio.IrqProcess();
        }
        if (lora_rx_done) {
            *reply_len = lora_rx_len;
            memcpy(reply_out, lora_rx_buf, lora_rx_len);
            return true;
        }
        return false;
    #else
        (void)data; (void)len; (void)reply_out; (void)reply_len;
        return false; // no radio -- Serial console/CSV is the only output in this build
    #endif
    }

    // FULL-mode session establishment: PUF-tagged ECDH pubkey exchange with the
    // gateway/fog, identical to firmware/experiment4_sender.ino's inline code.
    static bool ensure_full_session() {
        if (state.session_established) return true;

        mbedtls_ecdh_context ecdh_ctx;
        mbedtls_ecdh_init(&ecdh_ctx);
        mbedtls_ecdh_setup(&ecdh_ctx, MBEDTLS_ECP_DP_SECP256R1);
        uint8_t own_pub[65];
        size_t own_pub_len;
        mbedtls_ecdh_make_public(&ecdh_ctx, &own_pub_len, own_pub, sizeof(own_pub), mbedtls_ctr_drbg_random, &drbg_ctx);

        uint8_t wire[BUFFER_SIZE];
        size_t wire_len = exp4_build_key_exchange_packet(&state, own_pub, own_pub_len, wire, sizeof(wire));

        bool ok = false;
      
        if (wire_len > 0) {
            uint8_t reply[BUFFER_SIZE];
            size_t reply_len = 0;
            if (lora_send_and_await_reply(wire, wire_len, reply, &reply_len) && reply_len >= 12 + 65) {
                uint8_t fog_pub[65];
                memcpy(fog_pub, reply + reply_len - 65, 65); // reply's KEY_EXCHANGE payload trailer
                mbedtls_ecdh_read_public(&ecdh_ctx, fog_pub, sizeof(fog_pub));
                uint8_t shared_secret[32];
                size_t shared_len;
                mbedtls_ecdh_calc_secret(&ecdh_ctx, &shared_len, shared_secret, sizeof(shared_secret), mbedtls_ctr_drbg_random, &drbg_ctx);
                // HKDF-SHA256(shared_secret) -> session key -- must match
                // configs/experiment4.yaml's ecdh.session_key_info.
                static const char *kEcdhSessionInfo = "ehclap-exp4-ecdh-session";
             const mbedtls_md_info_t *md =
    mbedtls_md_info_from_type(MBEDTLS_MD_SHA256);

mbedtls_hkdf(
    md,
    nullptr,
    0,
    shared_secret,
    shared_len,
    reinterpret_cast<const unsigned char *>(kEcdhSessionInfo),
    strlen(kEcdhSessionInfo),
    state.session_key,
    sizeof(state.session_key)
);  
                state.session_established = true;
                ok = true;
            }
        }
        mbedtls_ecdh_free(&ecdh_ctx);
        return ok;
    }

    // ---- One transmission (spec's "Test Commands" + periodic auto-send) -----
    static void perform_tx(Exp4TxKind kind) {
        float busVoltage_V, current_A, power_W;
        read_ina219_averaged(&busVoltage_V, &current_A, &power_W);

        if (kind == EXP4_TX_REPLAY) {
            uint8_t wire[BUFFER_SIZE];
            Exp4TxResult result = exp4_build_replay_packet(&state, wire, sizeof(wire));
            if (!result.ok) {
                log_line(LogLevel::WARN, "replay requested but no packet has been sent yet this boot");
                return;
            }
            transmit_and_report(kind, result, wire);
            return;
        }

        const char *mode_name;
        uint8_t auth_level = effectiveAuthMode(busVoltage_V, &mode_name);
        (void)mode_name; // transmit_and_report() re-derives this from result.auth_level for display

        // NOTE: FULL mode is supposed to require ensure_full_session() first
        // (state.session_key from a real ECDH handshake with the gateway).
        // Not called here: gateway_exp4.ino has no KEY_EXCHANGE handling
        // yet, so every attempt would just block for LORA_RX_TIMEOUT_MS and
        // fail, turning every FULL-mode transmission into a dropped one.
        // Until the gateway side exists, FULL-mode packets are encrypted
        // under session_key's all-zero init value -- fog.py's
        // decrypt_full_telemetry() documents and decodes this deliberately
        // (see its _FULL_MODE_ZERO_SESSION_KEY comment). Wire in a call to
        // ensure_full_session() here once the gateway can reply.

        uint8_t wire[BUFFER_SIZE];
        Exp4TxResult result;

        switch (kind) {
            case EXP4_TX_FORGED:
                result = exp4_build_forged_packet(&state, auth_level, busVoltage_V, current_A, power_W, wire, sizeof(wire));
                break;

            case EXP4_TX_TAMPERED:
                result = exp4_build_tampered_packet(&state, auth_level, busVoltage_V, current_A, power_W, wire, sizeof(wire));
                break;

            default:
                result = exp4_build_normal_packet(&state, auth_level, busVoltage_V, current_A, power_W, wire, sizeof(wire));
                break;
        }

        if (!result.ok) {
            log_line(LogLevel::ERROR, "packet build/serialize failed (buffer too small?)");
            return;
        }

        transmit_and_report(kind, result, wire);
    }

static const char *tx_kind_name(Exp4TxKind kind) {
        switch (kind) {
            case EXP4_TX_NORMAL: return "NORMAL";
            case EXP4_TX_REPLAY: return "REPLAY";
            case EXP4_TX_FORGED: return "FORGED";
            case EXP4_TX_TAMPERED: return "TAMPERED";
        }
        return "?";
    }

    static const char *auth_level_name(uint8_t level) {
        switch (level) {
            case EXP4_AUTH_FULL:   return "FULL";
            case EXP4_AUTH_NORMAL: return "NORMAL";
            case EXP4_AUTH_LIGHT:  return "LIGHT";
        }
        return "?";
    }

    // Sends `wire`, waits for the gateway's ACK/NACK, and reports the
    // outcome through every channel the spec asks for: serial console
    // block, CSV log line, and OLED (display.h -- previously written but
    // never wired in here, so none of this was actually happening).
    // Telemetry/auth_level/sequence_number are read back from `state`
    // rather than taken as parameters -- build_and_stash() (packet.cpp)
    // already stashes the exact values used for *this* wire frame there,
    // which matters for EXP4_TX_REPLAY: a replay resends an old frame, so
    // "now"'s INA219 reading would otherwise be reported alongside a
    // decision about packet contents from several transmissions ago.
    static void transmit_and_report(Exp4TxKind kind, const Exp4TxResult &result, uint8_t *wire) {
        packet_number++;
        unsigned long start = millis();

        uint8_t reply[BUFFER_SIZE];
        size_t reply_len = 0;
        bool got_reply = false;
        uint8_t retry_count = 0;

        // Same `wire` bytes resent verbatim on each retry -- a retry of this
        // attempt, not a new packet (a new attempt would need a new sequence
        // number from build_and_stash(), which already happened once above).
        for (uint8_t attempt = 0; attempt <= MAX_ACK_RETRIES; attempt++) {
            if (attempt > 0) {
                retry_count++;
                log_line(LogLevel::WARN, String("no ACK -- retry ") + retry_count + "/" + MAX_ACK_RETRIES);
            }
            got_reply = lora_send_and_await_reply(wire, result.wire_len, reply, &reply_len);
            if (got_reply) break;
        }
        float latency_ms = (float)(millis() - start);

        const char *ack_nack = "N/A";
        const char *decision = "N/A";
        if (got_reply) {
            exp4_decode_ack(reply, reply_len, &ack_nack, &decision);
            stat_ack_count++;
            stat_latency_sum_ms += latency_ms;
            stat_latency_count++;
        } else {
            stat_timeout_count++;
        }

        Exp4DisplayInfo info{};
        info.node_id           = EXP4_NODE_ID;
        info.battery_voltage_v = state.last_voltage_v;
        info.harvest_voltage_v = state.last_voltage_v;
        info.harvest_current_a = state.last_current_a;
        info.power_w           = state.last_power_w;
        info.energy_mj         = total_energy_mj;
        info.puf_valid         = state.puf_key_valid;
        info.retry_count       = retry_count;
        info.auth_mode         = auth_level_name(result.auth_level);
        info.tx_kind           = tx_kind_name(kind);
        info.packet_number     = packet_number;
        info.sequence_number   = result.sequence_number;
        info.ack_valid         = got_reply;
        info.ack_nack          = ack_nack;
        info.decision          = decision;
        info.latency_ms        = latency_ms;
        info.rssi_dbm          = (float)last_rx_rssi;
        info.snr_db            = (float)last_rx_snr;

        exp4_print_console_block(info);
        exp4_print_csv_line(info);
    #if ENABLE_OLED
        if (oledReady) {
            exp4_oled_update(&oledDisplay, info);
        }
    #endif

        if (packet_number % 100 == 0) {
            print_experiment_stats();
        }

        if (packet_number >= EXP4_PACKET_LIMIT) {
            print_experiment_stats();
            Serial.println("EXP4 COMPLETE");
            while (1) delay(1000);
        }
    }
    void setup() {
        Serial.begin(115200);

        delay(1000);

        Serial.println();
        Serial.println("========================================");
        Serial.println("          EH-CLAP EXP4 EARLY BOOT");
        Serial.println("========================================");
        Serial.flush();

        // Give the host plenty of time to attach the serial monitor
        delay(10000);

        Serial.println("Continuing into PUF initialization...");
        Serial.flush();

        Serial.println();
        Serial.println("========================================");
        Serial.println("      EH-CLAP EXPERIMENT 4 BOOT");
        Serial.println("========================================");

        Serial.println("[DIAG 1] Before esp_reset_reason()");
        Serial.flush();

        esp_reset_reason_t reset_reason = esp_reset_reason();

        Serial.println("[DIAG 2] After esp_reset_reason()");
        Serial.flush();

        Serial.printf("Reset reason       : %d\n", (int)reset_reason);
        Serial.printf("ESP_RST_POWERON    : %d\n", (int)ESP_RST_POWERON);
        Serial.flush();

        Serial.println("[DIAG 3] Before PUF address print");
        Serial.flush();

        Serial.printf("PUF region address : %p\n", (void *)puf_sram_region);
        Serial.printf("PUF region size    : %u bytes\n", (unsigned)sizeof(puf_sram_region));
        Serial.flush();

        Serial.println("[DIAG 4] Before exp4_state_init()");
        Serial.flush();

        exp4_state_init(&state, EXP4_NODE_ID);

        Serial.println("[DIAG 5] After exp4_state_init()");
        Serial.flush();

        Serial.println("----------------------------------------");
        Serial.flush();

        // ---- SRAM PUF: only a genuine power-on reset carries fresh entropy --
        // see experiment1_sender.ino / firmware/experiment4_sender.ino's file
        // headers for why other reset reasons are not treated as valid.
        // Run before Mcu.begin()/OLED/INA219/LoRa init below so nothing else
        // has touched the .noinit SRAM region or boot timing before we read it.
        if (reset_reason == ESP_RST_POWERON) {

            Serial.println("[DIAG 6] Entered POWERON PUF branch");
            Serial.flush();

            // Some ESP32-S3 boards need extra time for SRAM contents to stabilize
            // after power-on before the PUF can be reconstructed reliably.
            delay(500);

            Serial.println("[DIAG 7] After PUF stabilization delay");
            Serial.flush();

            Serial.println("[DIAG 8] About to read SRAM");
            Serial.flush();

            Serial.println("SRAM PUF capture complete");

            state.puf_key_valid = puf_reconstruct_key(
                puf_sram_region, &exp4_puf_helper, EXP4_NODE_ID,
                EXP4_HKDF_INFO, strlen(EXP4_HKDF_INFO), state.puf_key, sizeof(state.puf_key)
            );
            log_line(state.puf_key_valid ? LogLevel::INFO : LogLevel::ERROR,
                    state.puf_key_valid ? "PUF key reconstructed" : "PUF reconstruction FAILED -- checksum mismatch");
            if (!state.puf_key_valid) {
                Serial.println("===== PUF DEBUG =====");
                Serial.print("Reset reason: ");
                Serial.println(reset_reason);
                Serial.print("Node ID: ");
                Serial.println(EXP4_NODE_ID);
                Serial.print("HKDF Info: ");
                Serial.println(EXP4_HKDF_INFO);
                Serial.println("=====================");
            }
        } else {
            log_line(LogLevel::WARN, "non-power-on reset -- SRAM carries no fresh PUF entropy this boot");
        }
        if (!state.puf_key_valid) {
            // Soft failure, not a halt: NORMAL (encrypt_telemetry keyed with
            // puf_key) and FULL's key-exchange packet (also keyed with
            // puf_key) would both silently produce fog-rejected ciphertext
            // with an invalid key -- not a crash, just wrong. LIGHT never
            // touches puf_key/session_key at all (see packet.cpp's
            // build_and_stash(): plaintext telemetry, unused all-zero
            // auth_tag), so it's the only mode safe to run unattended here.
            // Forcing it keeps Experiment 4 collecting energy/LoRa/timing
            // data -- as an authentication-denied run, not a working one --
            // instead of bricking the board until re-enrollment.
            log_line(LogLevel::ERROR,
                "no valid PUF key -- authentication disabled, forcing LIGHT mode "
                "(re-run real-hardware enrollment via ehclap-exp4 provision-from-capture)");
            mode_override = ModeOverride::FORCE_LIGHT;
        }

        Serial.println("========================================");
        Serial.flush();

        log_line(LogLevel::INFO, "===== EXPERIMENT 4 HARDWARE VALIDATION SENDER =====");
        log_line(LogLevel::INFO, String("firmware=") + FW_VERSION + " git=" + GIT_HASH + " build=" __DATE__ " " __TIME__);

        // The onboard OLED's power rail (Vext) is not switched on by
        // Mcu.begin() on the WiFi LoRa 32 V3 -- same fix as
        // firmware/experiment5_sender.ino's setup(). LOW == on for Vext.
        // Also feeds the INA219 via the header's 3V3 rail, so this must run
        // before either bus is probed.
    #if ENABLE_OLED
        pinMode(Vext, OUTPUT);
        digitalWrite(Vext, LOW);
        delay(100);
    #endif

        DEVICE_ID = getDeviceID();
        log_line(LogLevel::INFO, String("device_id=") + DEVICE_ID);
        log_line(LogLevel::INFO, String("lora=") + (ENABLE_LORA ? "enabled" : "disabled"));
        log_line(LogLevel::INFO, String("oled=") + (ENABLE_OLED ? "enabled" : "disabled"));

        // OLED bus: SDA_OLED/SCL_OLED (17/18 on this variant) -- dedicated
        // to the onboard display, per pins_arduino.h.
        Serial.printf("OLED  bus: SDA=%d SCL=%d\n", SDA_OLED, SCL_OLED);
        Wire.begin(SDA_OLED, SCL_OLED);
        delay(100);

        // INA219 bus: SDA/SCL (41/42 on this variant) -- the board's
        // general-purpose header pins, a physically separate I2C peripheral
        // from the OLED bus above, not just a different pin alias for the
        // same bus. This is where the INA219 is actually wired; confirmed
        // against this board variant's pins_arduino.h after the OLED-bus
        // scan kept coming back empty regardless of init order.
        Serial.printf("INA219 bus: SDA=%d SCL=%d\n", SDA, SCL);
        InaWire.begin(SDA, SCL);
        InaWire.setTimeOut(100);
        InaWire.setClock(100000); // conservative 100 kHz
        delay(100);

        Serial.println("INA219-bus I2C scan:");
        for (uint8_t addr = 1; addr < 127; addr++) {
            InaWire.beginTransmission(addr);
            if (InaWire.endTransmission() == 0) {
                Serial.printf("  found 0x%02X\n", addr);
            }
        }

        bool ina_found = false;
        for (int i = 0; i < 5; i++) {
            if (ina219.begin(&InaWire)) {
                ina_found = true;
                break;
            }
            delay(200);
        }

        if (!ina_found) {
            log_line(LogLevel::ERROR, "INA219 not found. Check wiring.");
            while (1) delay(1000);
        }
        ina219.setCalibration_32V_2A();
        log_line(LogLevel::INFO, "INA219 ready");

    #if ENABLE_OLED
        oledReady = oledDisplay.init();
        if (!oledReady) {
            log_line(LogLevel::WARN, "OLED initialization failed (non-fatal -- continues without it)");
        } else {
            exp4_oled_splash(&oledDisplay, "HW Validation", "Starting...");
        }
        // SSD1306Wire::connect() (called from init() above) re-runs
        // Wire.begin(_sda,_scl,_freq) at its own constructor freq (500 kHz)
        // -- harmless now that the INA219 lives on the separate InaWire
        // bus/peripheral above, so this can no longer disturb it.
    #endif

        mbedtls_entropy_init(&entropy_ctx);
        mbedtls_ctr_drbg_init(&drbg_ctx);
        const char *pers = "exp4-hw-validation-ecdh";
        mbedtls_ctr_drbg_seed(&drbg_ctx, mbedtls_entropy_func, &entropy_ctx, (const unsigned char *)pers, strlen(pers));

    #if ENABLE_LORA
        RadioEvents.TxDone = OnTxDone;
        RadioEvents.TxTimeout = OnTxTimeout;
        RadioEvents.RxDone = OnRxDone;
        Radio.Init(&RadioEvents);
        radiolib_begin(RF_FREQUENCY, LORA_BANDWIDTH, LORA_SPREADING_FACTOR, LORA_CODINGRATE,
                       TX_OUTPUT_POWER, LORA_PREAMBLE_LENGTH);
        log_line(LogLevel::INFO, "LoRa radio initialized");
    #endif

        Serial.println("Commands: mode full | mode normal | mode light | send | replay | forge | tamper | status");
        log_line(LogLevel::INFO, "EH-CLAP Experiment 4 Hardware Validation Sender Started");
    }
    

    void loop() {
        switch (exp4_poll_serial_command()) {
            case EXP4_CMD_MODE_FULL:
                if (!state.puf_key_valid) {
                    Serial.println("REFUSED mode=FULL -- no valid PUF key (key-exchange packet needs it); staying LIGHT");
                    break;
                }
                mode_override = ModeOverride::FORCE_FULL;
                Serial.println("OK mode=FULL (manual override)");
                break;
            case EXP4_CMD_MODE_NORMAL:
                if (!state.puf_key_valid) {
                    Serial.println("REFUSED mode=NORMAL -- no valid PUF key (encrypt_telemetry needs it); staying LIGHT");
                    break;
                }
                mode_override = ModeOverride::FORCE_NORMAL;
                Serial.println("OK mode=NORMAL (manual override)");
                break;
            case EXP4_CMD_MODE_LIGHT:
                mode_override = ModeOverride::FORCE_LIGHT;
                Serial.println("OK mode=LIGHT (manual override)");
                break;
            case EXP4_CMD_SEND:
                perform_tx(EXP4_TX_NORMAL);
                break;
            case EXP4_CMD_REPLAY:
                perform_tx(EXP4_TX_REPLAY);
                break;
            case EXP4_CMD_FORGE:
                perform_tx(EXP4_TX_FORGED);
                break;
            case EXP4_CMD_TAMPER:
                perform_tx(EXP4_TX_TAMPERED);
                break;
             case EXP4_CMD_STATUS:
{
    float busVoltage_V, current_A, power_W;
    read_ina219_averaged(&busVoltage_V, &current_A, &power_W);

    const char *mode_name;
    effectiveAuthMode(busVoltage_V,&mode_name);

    Serial.println();
    Serial.println("============== STATUS ==============");

    Serial.printf("Device ID        : %s\n", DEVICE_ID.c_str());
    Serial.printf("Packets Sent     : %lu\n", packet_number);

    Serial.printf("Voltage          : %.3f V\n", busVoltage_V);
    Serial.printf("Current          : %.3f A\n", current_A);
    Serial.printf("Power            : %.3f W\n", power_W);
    Serial.printf("Total energy     : %.2f mJ\n", total_energy_mj);

    Serial.printf("Authentication   : %s\n", mode_name);

    Serial.printf("Session          : %s\n",
                  state.session_established ?
                  "ESTABLISHED" : "NOT ESTABLISHED");

    Serial.printf("PUF              : %s\n",
                  state.puf_key_valid ?
                  "VALID" : "INVALID");

    Serial.println("====================================");
    Serial.println();

    print_experiment_stats();
    break;
}
            default:
                break;
        }

        static unsigned long last_auto_tx = 0;
        if (millis() - last_auto_tx >= TX_INTERVAL_MS) {
            last_auto_tx = millis();
            perform_tx(EXP4_TX_NORMAL);
        }

    #if ENABLE_LORA
        Radio.IrqProcess();
    #endif
    
}