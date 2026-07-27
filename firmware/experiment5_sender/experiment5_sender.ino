/*
 * EH-CLAP v3 -- Experiment 5 (Anchor Stability vs Supply Voltage) firmware.
 *
 * Refactored from firmware/sender_node02.ino -- literally "the existing
 * Experiment 5 sender" this repo already had (same EXP5_LABEL / INA219 /
 * selectAuthMode() voltage-tier logic). Per the brief ("reuse the
 * existing sender wherever possible, do NOT rewrite it, refactor only if
 * needed"), this keeps that sketch's INA219 measurement, device ID,
 * voltage-label, and auth-mode-selection logic intact and changes only:
 *
 *   1. LoRa is now optional (ENABLE_LORA below) -- every Radio.* call is
 *      wrapped in #if ENABLE_LORA; the original always transmitted.
 *   2. Ad hoc Serial.println() debug chatter is replaced with structured
 *      INFO/WARN/ERROR log lines (matching experiment1_sender.ino's
 *      convention).
 *   3. The CSV serial line matches experiment5.capture.SerialVoltageSource's
 *      parser exactly:
 *
 *          CSV,<voltage_label>,<timestamp_ms>,<voltage_v>,<current_a>,<power_w>,<energy_j>,<device_id>
 *
 *      in SI units (volts/amps/watts/joules, not mA/mW/uJ like the
 *      original) -- matching experiment1_sender.ino/experiment2_sender.ino's
 *      convention for parser simplicity. It deliberately does **not**
 *      send RF confidence, BER, or an auth mode: this board has no CNN
 *      and no host-stored PUF reference to compute either one. Those are
 *      filled in on the PC by experiment5.analyzer (see
 *      experiment5/README.md's "Serial protocol vs. the enriched CSV").
 *   4. An optional GPIO marker pin pulses around each INA219 read, for
 *      external logic-analyzer/scope synchronization (same idea as
 *      experiment2_sender.ino's GPIO_TIMING_PIN).
 *   5. Build info (firmware version, git hash if available, build
 *      timestamp) is logged once at boot, matching experiment1_sender.ino.
 *   6. The onboard SSD1306 OLED now shows live experiment status. The
 *      Heltec ESP32 Dev-Boards library (v2.1.6, bundled with board
 *      package "Heltec ESP32 series Dev-boards" v3.3.8) does NOT expose a
 *      ready-to-use extern `display` object the way older Heltec examples
 *      assume -- see the comment above oledDisplay's declaration below for
 *      why `display.clear()/drawString()` used to fail to link.
 *
 * NOT compiled or flashed against real hardware in this environment (no
 * Arduino toolchain available) -- verify on your bench.
 */

#include "LoRaWan_APP.h"
#include "Arduino.h"
#include <Wire.h>
#include <Adafruit_INA219.h>
#include <math.h>
#include "HT_SSD1306Wire.h"

// ---- LoRa: optional, per the brief -----------------------------------------
// The original sender_node02.ino always transmitted; Experiment 5's
// analysis only needs the INA219 telemetry over USB serial, so LoRa is
// now a build-time opt-in.
#define ENABLE_LORA 1

#define RF_FREQUENCY                915000000  // Hz -- only used if ENABLE_LORA
#define TX_OUTPUT_POWER             5           // dBm

#define LORA_BANDWIDTH              0           // 0: 125 kHz
#define LORA_SPREADING_FACTOR       7           // SF7
#define LORA_CODINGRATE             1           // 4/5
#define LORA_PREAMBLE_LENGTH        8
#define LORA_SYMBOL_TIMEOUT         0
#define LORA_FIX_LENGTH_PAYLOAD_ON  false
#define LORA_IQ_INVERSION_ON        false

#define BUFFER_SIZE                 128

// Change this before each voltage run (same convention as the original sender).
#define EXP5_LABEL "V3.9"

// Number of samples to collect before halting, so each voltage tier stops
// automatically instead of running forever.
#define TOTAL_SAMPLES               100

#define FW_VERSION                  "2.0.0"
#ifndef GIT_HASH
#define GIT_HASH                    "unknown"  // pass -DGIT_HASH=\"$(git rev-parse --short HEAD)\" at build time
#endif

// Optional GPIO marker pin -- pulses HIGH around each INA219 read so a
// logic analyzer/scope can align its trace to the exact sampling window.
// Set to -1 to disable.
// NOTE: GPIO17 is SDA_OLED on the Heltec WiFi LoRa 32 V3 (see
// pins_arduino.h) -- pulsing it would collide with the OLED's I2C bus, so
// the marker was moved to GPIO4 (unused on this board) when OLED support
// was added.
#define GPIO_MARKER_PIN             4

char txpacket[BUFFER_SIZE];

double captureNumber = 0;
bool lora_idle = true;

unsigned long authStart = 0;
unsigned long authEnd = 0;
static RadioEvents_t RadioEvents;

unsigned long totalCaptures = 0;
unsigned long txSuccess = 0;
unsigned long txFailed  = 0;

Adafruit_INA219 ina219;

// ---- OLED --------------------------------------------------------------
// The Heltec ESP32 Dev-Boards library (v2.1.6, installed under board
// package "Heltec ESP32 series Dev-boards" v3.3.8) does NOT declare an
// extern `display` object in any header it ships. A global
// `SSD1306Wire display(...)` instance *is* defined inside the library's
// own LoRaWan_APP.cpp (used internally by LoRaWAN.displayJoining() etc.),
// but that definition is never forward-declared in LoRaWan_APP.h. That's
// why plain `display.clear()/drawString()` calls failed to compile
// ("display was not declared") -- no header brings that symbol into
// scope -- and why naively adding `SSD1306Wire display(...)` ourselves to
// "fix" it failed to link ("multiple definition of display") -- it
// collided with the library's own internal instance, which is always
// compiled in because LoRaWan_APP.cpp is part of this library and we
// already include LoRaWan_APP.h for Mcu/Radio.
//
// The fix used here is the same one Heltec's own official V3 examples
// use (see examples/Factory_Test/WiFi_LoRa_32_V3/.../*.ino, which
// declares its own `factory_display`): construct our own SSD1306Wire
// instance under a distinct name, wired to this board's OLED pins
// (SDA_OLED/SCL_OLED/RST_OLED, from pins_arduino.h) using the official
// HT_SSD1306Wire.h API (init/clear/drawString/display), which is what
// this library version actually exposes.
SSD1306Wire oledDisplay(0x3c, 500000, SDA_OLED, SCL_OLED, GEOMETRY_128_64, RST_OLED);
bool oledReady = false;



String DEVICE_ID;

// ---- structured logging ---------------------------------------------------
enum class LogLevel { INFO, WARN, ERROR };

void log_line(LogLevel level, const String &message) {
    const char *tag = level == LogLevel::INFO ? "INFO" : level == LogLevel::WARN ? "WARN" : "ERROR";
    Serial.printf("%s %s\n", tag, message.c_str());
}

String getDeviceID() {
    uint64_t chipId = ESP.getEfuseMac();
    char deviceId[13]; // 12 hex chars + null terminator

    sprintf(deviceId, "%04X%08X",
            (uint16_t)(chipId >> 32),
            (uint32_t)chipId);

    return String(deviceId);
}

// Kept from the original sender: local FULL/NORMAL/LIGHT classification
// for on-device logging only. experiment5's actual auth-mode decision is
// derived on the PC (experiment5.thresholds.VoltageDecisionEngine) from
// statistics pooled across the whole voltage sweep -- this local estimate
// is not sent over the wire.
const char* selectAuthMode(float busVoltage_V) {
    if (busVoltage_V >= 4.00f) return "FULL";
    if (busVoltage_V >= 3.70f) return "NORMAL";
    return "LIGHT";
}
// Redraws the OLED with the latest sample. A no-op if the display failed
// to initialize -- OLED problems must never affect the experiment itself.
void updateOLED(float voltage,
                float current,
                float power,
                const char *mode,
                uint32_t sample)
{
    if (!oledReady) {
        return;
    }

    oledDisplay.clear();
    oledDisplay.setFont(ArialMT_Plain_10);

    oledDisplay.drawString(0, 0,  "EH-CLAP Exp-5");
    oledDisplay.drawString(0, 10, "Sample: " + String(sample) + " /" + String((unsigned long)TOTAL_SAMPLES));
    oledDisplay.drawString(0, 20, "V:" + String(voltage, 2) + "V  I:" + String(current * 1000.0f, 1) + "mA");
    oledDisplay.drawString(0, 30, "Power: " + String(power * 1000.0f, 1) + " mW");
    oledDisplay.drawString(0, 40, "Mode: " + String(mode));
    oledDisplay.drawString(0, 50, "Lbl:" + String(EXP5_LABEL) + " " + DEVICE_ID.substring(DEVICE_ID.length() - 4));

    oledDisplay.display();
}

void setup() {
 
    Serial.begin(115200);
    delay(2000);
    RadioEvents.TxDone = OnTxDone;
RadioEvents.TxTimeout = OnTxTimeout;

Radio.Init(&RadioEvents);

    log_line(LogLevel::INFO, "===== EXPERIMENT 5 ANCHOR-STABILITY SENDER =====");
    log_line(LogLevel::INFO, String("firmware=") + FW_VERSION + " git=" + GIT_HASH + " build=" __DATE__ " " __TIME__);

    Mcu.begin(HELTEC_BOARD, SLOW_CLK_TPYE);

    // The onboard OLED's power rail (Vext) is not switched on by
    // Mcu.begin() on the WiFi LoRa 32 V3 -- Heltec's own V3 examples
    // (e.g. examples/LoRaBasic/LoRaSenderShow) drive it manually before
    // touching the display, so we do the same here.
    // LOW == on for Vext on this board (see Heltec's own
    // examples/LoRaBasic/LoRaSenderShow.ino, which does the same thing);
    // not pulling in heltec.h here just for the VEXT_ON_LEVEL macro.
    pinMode(Vext, OUTPUT);
    digitalWrite(Vext, LOW);
    delay(100);

    oledReady = oledDisplay.init();
    if (!oledReady) {
        log_line(LogLevel::WARN, "OLED initialization failed");
    } else {
        oledDisplay.clear();
        oledDisplay.setFont(ArialMT_Plain_10);
        oledDisplay.drawString(0, 0,  "EH-CLAP");
        oledDisplay.drawString(0, 15, "Experiment 5");
        oledDisplay.drawString(0, 30, "Starting...");
        oledDisplay.display();
        delay(1000);
    }

    DEVICE_ID = getDeviceID();
    log_line(LogLevel::INFO, String("device_id=") + DEVICE_ID);
    log_line(LogLevel::INFO, String("run_label=") + EXP5_LABEL);
    log_line(LogLevel::INFO, String("lora=") + (ENABLE_LORA ? "enabled" : "disabled"));

    if (GPIO_MARKER_PIN >= 0) {
        pinMode(GPIO_MARKER_PIN, OUTPUT);
        digitalWrite(GPIO_MARKER_PIN, LOW);
    }

    Wire.begin();

    if (!ina219.begin()) {
        log_line(LogLevel::ERROR, "INA219 not found. Check wiring.");
        while (1) {
            delay(1000);
        }
    }

    ina219.setCalibration_32V_2A();
    log_line(LogLevel::INFO, "INA219 ready");

    captureNumber = 0;

#if ENABLE_LORA
    RadioEvents.TxDone = OnTxDone;
    RadioEvents.TxTimeout = OnTxTimeout;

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
        3000
    );
    log_line(LogLevel::INFO, "LoRa radio initialized");
#endif

    log_line(LogLevel::INFO, "EH-CLAP Experiment 5 Sender Started");
}

void loop()
{
    if (lora_idle == true)
    {
        delay(250);

        captureNumber++;
        totalCaptures++;

        if (captureNumber > TOTAL_SAMPLES) {
            log_line(LogLevel::INFO, "===== EXPERIMENT COMPLETE =====");
            while (true) {
                delay(1000);
            }
        }

        if (GPIO_MARKER_PIN >= 0) {
            digitalWrite(GPIO_MARKER_PIN, HIGH);
        }
        authStart = micros();

        float busVoltage_V = ina219.getBusVoltage_V();
        float current_A    = fabs(ina219.getCurrent_mA()) / 1000.0f;
        float power_W       = ina219.getPower_mW() / 1000.0f;

        const char* authMode = selectAuthMode(busVoltage_V);
        Serial.println("OLED Update");
       Serial.println("OLED Update");

updateOLED(
    busVoltage_V,
    current_A,
    power_W,
    authMode,
    captureNumber
);
        unsigned long timestamp_ms = millis();

        authEnd = micros();
        float duration_s = (authEnd - authStart) / 1.0e6f;
        float energy_J     = power_W * duration_s;

        if (GPIO_MARKER_PIN >= 0) {
            digitalWrite(GPIO_MARKER_PIN, LOW);
        }

        log_line(LogLevel::INFO,
            String("capture ") + (unsigned long)captureNumber +
            ": V=" + busVoltage_V + " A=" + current_A + " W=" + power_W +
            " mode=" + authMode);

        // CSV protocol -- parsed by experiment5.capture.SerialVoltageSource.
        // Deliberately just telemetry: no RF confidence/BER/auth-mode
        // here (this board can't compute either) -- see the file header.
        Serial.printf(
            "CSV,%s,%lu,%.4f,%.6f,%.6f,%.9f,%s\n",
            EXP5_LABEL,
            timestamp_ms,
            busVoltage_V,
            current_A,
            power_W,
            energy_J,
            DEVICE_ID.c_str()
        );

#if ENABLE_LORA
        snprintf(
            txpacket,
            BUFFER_SIZE,
            "EXP5,%lu,%.2f,%.2f,%s,%s",
            (unsigned long)captureNumber,
            busVoltage_V,
            current_A * 1000.0f,
            DEVICE_ID.c_str(),
            authMode
        );
        Radio.Send((uint8_t *)txpacket, strlen(txpacket));
#else
        lora_idle = true; // no radio in flight -- proceed straight to the next capture
#endif
    }

#if ENABLE_LORA
    Radio.IrqProcess();
#endif
}

#if ENABLE_LORA
//------------------------------------------------------------

void OnTxDone(void)
{
    txSuccess++;
    log_line(LogLevel::INFO, "TX Done");
    lora_idle = true;
}

//------------------------------------------------------------

void OnTxTimeout(void)
{
    txFailed++;
    Radio.Sleep();
    log_line(LogLevel::WARN, "TX Timeout");
    lora_idle = true;
}
#endif
