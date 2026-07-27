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

    #include "LoRaWan_APP.h"
    #include "Arduino.h"
    #include <Wire.h>
    #include <Adafruit_INA219.h>
    #include <math.h>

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
    

    // ---- thresholds -- keep in sync with configs/experiment4.yaml ------------
    #define LOW_THRESHOLD_V   3.40f
    #define HIGH_THRESHOLD_V  4.20f

    // ---- LoRa: optional, same convention as every other firmware in this repo.
    // Flip to 1 on a bench with both sender_exp4 and gateway_exp4 flashed and
    // powered; the smoke test's ACK/NACK/RSSI/SNR/latency fields are "N/A"
    // with this at 0 since there is then no return channel.
    #define ENABLE_LORA 1

    #define RF_FREQUENCY                865000000
    #define TX_OUTPUT_POWER             5
    #define LORA_BANDWIDTH              0
    #define LORA_SPREADING_FACTOR       7
    #define LORA_CODINGRATE             1
    #define LORA_PREAMBLE_LENGTH        8
    #define LORA_SYMBOL_TIMEOUT         0
    #define LORA_FIX_LENGTH_PAYLOAD_ON  false
    #define LORA_IQ_INVERSION_ON        false
    #define LORA_RX_TIMEOUT_MS          3000

    #define BUFFER_SIZE       160
    #define TX_INTERVAL_MS    5000  // periodic auto-send cadence (spec: "transmit packets periodically")

    #define FW_VERSION "1.0.0"
    #ifndef GIT_HASH
    #define GIT_HASH "unknown"
#endif


    // ---- SRAM PUF: same ".noinit" cold-boot technique as experiment1_sender.ino
    // / firmware/experiment4_sender.ino ----
    __attribute__((section(".noinit"))) static uint8_t puf_sram_region[1024];

    Adafruit_INA219 ina219;

    String DEVICE_ID;
    Exp4SenderState state;
    uint32_t packet_number = 0; // this sender's own send-attempt counter (spec's "Packet Number")

    enum class ModeOverride { AUTO, FORCE_FULL, FORCE_NORMAL, FORCE_LIGHT };
    ModeOverride mode_override = ModeOverride::AUTO;

    static mbedtls_entropy_context entropy_ctx;
    static mbedtls_ctr_drbg_context drbg_ctx;

    // ---- forward declarations (explicit, not relying on Arduino's ctags-based
    // auto-prototyping, which is unreliable for reference-parameter signatures)
    static bool ensure_full_session();
    static void perform_tx(Exp4TxKind kind);
    static void transmit_and_report(Exp4TxKind kind, const Exp4TxResult &result, uint8_t *wire, float voltage_v, float current_a, float power_w);
    static const char *tx_kind_name(Exp4TxKind kind);

    enum class LogLevel { INFO, WARN, ERROR };
    void log_line(LogLevel level, const String &message) {
        const char *tag = level == LogLevel::INFO ? "INFO" : level == LogLevel::WARN ? "WARN" : "ERROR";
        Serial.printf("%s %s\n", tag, message.c_str());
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
        float busVoltage_V = ina219.getBusVoltage_V();
        float current_A    = fabs(ina219.getCurrent_mA()) / 1000.0f;
        float power_W       = ina219.getPower_mW() / 1000.0f;

        if (kind == EXP4_TX_REPLAY) {
            uint8_t wire[BUFFER_SIZE];
            Exp4TxResult result = exp4_build_replay_packet(&state, wire, sizeof(wire));
            if (!result.ok) {
                log_line(LogLevel::WARN, "replay requested but no packet has been sent yet this boot");
                return;
            }
            transmit_and_report(kind, result, wire, busVoltage_V, current_A, power_W);
            return;
        }

        const char *mode_name;
        uint8_t auth_level = effectiveAuthMode(busVoltage_V, &mode_name);
        (void)mode_name; // transmit_and_report() re-derives this from result.auth_level for display

     #if ENABLE_AUTH

if (!fullSessionEstablished)
{
    Serial.println("WARN FULL session not established -- skipping this transmission");
    return;
}

#endif

transmit_and_report();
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
        transmit_and_report(kind, result, wire, busVoltage_V, current_A, power_W);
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

    static void transmit_and_report(Exp4TxKind kind, const Exp4TxResult &result, uint8_t *wire, float voltage_v, float current_a, float power_w) {
        packet_number++;
        unsigned long start = millis();

        uint8_t reply[BUFFER_SIZE];
        size_t reply_len = 0;
        bool got_reply = lora_send_and_await_reply(wire, result.wire_len, reply, &reply_len);
    }
    void setup() {
        Serial.begin(115200);
        delay(2000);

        log_line(LogLevel::INFO, "===== EXPERIMENT 4 HARDWARE VALIDATION SENDER =====");
        log_line(LogLevel::INFO, String("firmware=") + FW_VERSION + " git=" + GIT_HASH + " build=" __DATE__ " " __TIME__);

        Mcu.begin(HELTEC_BOARD, SLOW_CLK_TPYE);

        DEVICE_ID = getDeviceID();
        log_line(LogLevel::INFO, String("device_id=") + DEVICE_ID);
        log_line(LogLevel::INFO, String("lora=") + (ENABLE_LORA ? "enabled" : "disabled"));

        Wire.begin();
        if (!ina219.begin()) {
            log_line(LogLevel::ERROR, "INA219 not found. Check wiring.");
            while (1) delay(1000);
        }
        ina219.setCalibration_32V_2A();
        log_line(LogLevel::INFO, "INA219 ready");

        exp4_state_init(&state, EXP4_NODE_ID);

        // ---- SRAM PUF: only a genuine power-on reset carries fresh entropy --
        // see experiment1_sender.ino / firmware/experiment4_sender.ino's file
        // headers for why other reset reasons are not treated as valid.
        if (esp_reset_reason() == ESP_RST_POWERON) {
            // Some ESP32-S3 boards need extra time for SRAM contents to stabilize
            // after power-on before the PUF can be reconstructed reliably.
            delay(500);

            Serial.println("SRAM:");
            for (int i = 0; i < 32; i++) {
                Serial.printf("%02X ", puf_sram_region[i]);
            }
            Serial.println();

            state.puf_key_valid = puf_reconstruct_key(
                puf_sram_region, &exp4_puf_helper, EXP4_NODE_ID,
                EXP4_HKDF_INFO, strlen(EXP4_HKDF_INFO), state.puf_key, sizeof(state.puf_key)
            );
            log_line(state.puf_key_valid ? LogLevel::INFO : LogLevel::ERROR,
                    state.puf_key_valid ? "PUF key reconstructed" : "PUF reconstruction FAILED -- checksum mismatch");
            if (!state.puf_key_valid) {
                Serial.println("===== PUF DEBUG =====");
                Serial.print("Reset reason: ");
                Serial.println(esp_reset_reason());
                Serial.print("Node ID: ");
                Serial.println(EXP4_NODE_ID);
                Serial.print("HKDF Info: ");
                Serial.println(EXP4_HKDF_INFO);
                Serial.println("=====================");
            }
        } else {
            log_line(LogLevel::WARN, "non-power-on reset -- SRAM carries no fresh PUF entropy this boot; halting");
        }
        if (!state.puf_key_valid) {
            while (1) delay(1000); // no valid PUF key -- cannot authenticate in any mode
        }

        mbedtls_entropy_init(&entropy_ctx);
        mbedtls_ctr_drbg_init(&drbg_ctx);
        const char *pers = "exp4-hw-validation-ecdh";
        mbedtls_ctr_drbg_seed(&drbg_ctx, mbedtls_entropy_func, &entropy_ctx, (const unsigned char *)pers, strlen(pers));

    #if ENABLE_LORA
        RadioEvents.TxDone = OnTxDone;
        RadioEvents.TxTimeout = OnTxTimeout;
        RadioEvents.RxDone = OnRxDone;
        Radio.Init(&RadioEvents);
        Radio.SetChannel(RF_FREQUENCY);
        Radio.SetTxConfig(MODEM_LORA, TX_OUTPUT_POWER, 0, LORA_BANDWIDTH, LORA_SPREADING_FACTOR, LORA_CODINGRATE,
                            LORA_PREAMBLE_LENGTH, LORA_FIX_LENGTH_PAYLOAD_ON, true, 0, 0, LORA_IQ_INVERSION_ON, 3000);
        Radio.SetRxConfig(MODEM_LORA, LORA_BANDWIDTH, LORA_SPREADING_FACTOR, LORA_CODINGRATE, 0, LORA_PREAMBLE_LENGTH,
                            LORA_SYMBOL_TIMEOUT, LORA_FIX_LENGTH_PAYLOAD_ON, 0, true, 0, 0, LORA_IQ_INVERSION_ON, true);
        log_line(LogLevel::INFO, "LoRa radio initialized");
    #endif

        Serial.println("Commands: mode full | mode normal | mode light | send | replay | forge | tamper | status");
        log_line(LogLevel::INFO, "EH-CLAP Experiment 4 Hardware Validation Sender Started");
    }

    void loop() {
        switch (exp4_poll_serial_command()) {
            case EXP4_CMD_MODE_FULL:
                mode_override = ModeOverride::FORCE_FULL;
                Serial.println("OK mode=FULL (manual override)");
                break;
            case EXP4_CMD_MODE_NORMAL:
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
    float busVoltage_V = ina219.getBusVoltage_V();
    float current_A = fabs(ina219.getCurrent_mA()) / 1000.0f;
    float power_W = ina219.getPower_mW() / 1000.0f;

    const char *mode_name;
    effectiveAuthMode(busVoltage_V,&mode_name);

    Serial.println();
    Serial.println("============== STATUS ==============");

    Serial.printf("Device ID        : %s\n", DEVICE_ID.c_str());
    Serial.printf("Packets Sent     : %lu\n", packet_number);

    Serial.printf("Voltage          : %.3f V\n", busVoltage_V);
    Serial.printf("Current          : %.3f A\n", current_A);
    Serial.printf("Power            : %.3f W\n", power_W);

    Serial.printf("Authentication   : %s\n", mode_name);

    Serial.printf("Session          : %s\n",
                  state.session_established ?
                  "ESTABLISHED" : "NOT ESTABLISHED");

    Serial.printf("PUF              : %s\n",
                  state.puf_key_valid ?
                  "VALID" : "INVALID");

    Serial.println("====================================");
    Serial.println();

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