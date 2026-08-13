/*
 * EH-CLAP v3 -- Experiment 5 (Anchor Stability vs Supply Voltage) firmware.
 *
 * Refactored from firmware/sender_node02.ino -- literally "the existing
 * Experiment 5 sender" this repo already had (same EXP5_LABEL / INA219 /
 * selectAuthMode() voltage-tier logic). Per the brief ("reuse the existing
 * sender wherever possible, do NOT rewrite it, refactor only if needed"),
 * this keeps that sketch's INA219 measurement, device ID, voltage-label,
 * and auth-mode-selection logic intact. The wire protocols are frozen and
 * must never change here -- both are owned by the PC side:
 *
 *   - CSV,<voltage_label>,<timestamp_ms>,<voltage_v>,<current_a>,<power_w>,<energy_j>,<device_id>
 *     parsed by experiment5.capture.SerialVoltageSource (7 fields, exactly
 *     this order, SI units). Any other serial line is skipped by that
 *     parser while it scans for one starting with "CSV," -- this firmware
 *     relies on that documented behavior for all of its INFO/WARN/ERROR
 *     logging and boot chatter.
 *   - "EXP5,<sample>,<voltage_v>,<current_ma>,<device_id>,<mode>" over LoRa.
 *
 * Everything below this line is how the sender gets to those two lines
 * reliably; none of it is visible on the wire.
 *
 * ---- Hardening pass (this revision) ----------------------------------
 * This experiment is meant to run unattended through a full voltage sweep
 * (multiple EXP5_LABEL tiers x TOTAL_SAMPLES each), so a single transient
 * I2C hiccup or a slow-to-attach OLED must never (a) corrupt a real
 * sample's timing/energy numbers, (b) inject a fabricated telemetry row
 * into the dataset experiment5.thresholds.VoltageDecisionEngine derives
 * FULL/NORMAL/LIGHT thresholds from, or (c) require a manual power-cycle
 * to recover from.
 *
 *   1. OLED is now fully optional (ENABLE_OLED below), matching
 *      ENABLE_LORA's existing convention. Every oledDisplay/updateOLED
 *      call is compiled out entirely when disabled -- no init, no I2C
 *      traffic, no per-sample overhead. Experiment 5 has never needed the
 *      OLED for anything scientific; it is a bench-convenience only.
 *   2. INA219 init now retries (INA219_RETRIES attempts, INA219_RETRY_
 *      DELAY_MS apart) before falling back to a slow (2 s), indefinitely
 *      repeating retry with visible WARN logging -- never a silent
 *      `while(1)` with a single printed line and no further output. This
 *      still does not start the experiment with zero working sensor: a
 *      100-sample run that can never produce one valid reading is worse
 *      than one that visibly waits for the wiring to be fixed and then
 *      proceeds on its own once it is.
 *   3. Per-sample health check uses Adafruit_INA219::success() (declared
 *      in Adafruit_INA219.h -- reflects whether the *specific* preceding
 *      register read actually ACKed on the bus), not a NaN check: the
 *      library's raw register read leaves its output variable untouched
 *      (uninitialized stack garbage, not necessarily NaN) when a
 *      transaction fails, so a NaN check would miss real failures.
 *      On failure: one re-init + re-read attempt; if still bad, that
 *      sample is logged as INA219_INVALID and skipped entirely -- no CSV
 *      line is emitted for it, and it does not count against
 *      TOTAL_SAMPLES. This is a deliberate deviation from "continue with
 *      a fabricated reading": the CSV protocol above is frozen and has no
 *      status column, so any value written into voltage_v/current_a would
 *      be silently trusted by the analyzer as a real capture -- injecting
 *      a garbage or zero reading would quietly corrupt the exact
 *      statistics this experiment exists to produce. Skipping is strictly
 *      safer and just as "never halts."
 *   4. authStart/authEnd -- renamed to the sampleStart_us/sampleEnd_us
 *      locals inside measureTelemetry() -- now use esp_timer_get_time()
 *      (64-bit, microsecond, monotonic from the ESP-IDF runtime) instead
 *      of micros() (32-bit, wraps every ~71 min). Bracket *only* ina219
 *      register reads: no OLED, no Serial, no delay(), no CSV/log
 *      formatting inside the timed window, so energy_j reflects the
 *      sampling cost the experiment actually cares about.
 *   5. The blocking `delay(SAMPLE_INTERVAL_MS)` between samples is now a
 *      non-blocking millis()-based wait, so Radio.IrqProcess() keeps
 *      running (LoRa TX-done/timeout IRQs serviced promptly) instead of
 *      being blocked out for the whole interval.
 *   6. Every compile-time knob (ENABLE_LORA, ENABLE_OLED, DEBUG_SERIAL,
 *      SAMPLE_INTERVAL_MS, INA219_RETRIES, TOTAL_SAMPLES, EXP5_LABEL) is
 *      grouped at the top of the file.
 *   7. Structured INFO/WARN/ERROR logging throughout (matching
 *      experiment1_sender.ino's convention); deterministic boot sequence
 *      messages (BOOT/I2C READY/INA219 READY/LORA READY/EXPERIMENT START).
 *   8. The onboard SSD1306 OLED (when ENABLE_OLED) shows live experiment
 *      status. The Heltec ESP32 Dev-Boards library (v2.1.6, bundled with
 *      board package "Heltec ESP32 series Dev-boards" v3.3.8) does NOT
 *      expose a ready-to-use extern `display` object the way older Heltec
 *      examples assume -- see the comment above oledDisplay's declaration
 *      below for why `display.clear()/drawString()` used to fail to link.
 *
 * Bugs fixed from the previous OLED-support revision (folded into the
 * hardening above, not separate now):
 *   - setup() called Radio.Init(&RadioEvents) once, unconditionally,
 *     *before* Mcu.begin() -- which is what actually brings up the
 *     SX1262's SPI pins -- then called it again, correctly, inside
 *     #if ENABLE_LORA later. Removed; Radio.Init() now happens exactly
 *     once, after Mcu.begin(), only when LoRa is enabled.
 *   - Wire.begin() (no args) ran after oledDisplay.init() rather than
 *     before it. Now a single explicit Wire.begin(SDA_OLED, SCL_OLED)
 *     runs first, before either peripheral touches the bus.
 *   - authStart/authEnd (and the GPIO marker pin) used to bracket the
 *     OLED update too, so energy_j measured OLED-render time. Fixed by
 *     item 4 above (and OLED being outside measureTelemetry() entirely).
 *   - A duplicated `Serial.println("OLED Update")` debug line removed.
 *
 * Explicitly NOT done, and why:
 *   - Rewriting every Arduino `String` use (DEVICE_ID, log_line(),
 *     updateOLED()'s text building) to static char buffers was not done.
 *     This sketch's String usage is small, bounded, and reallocates the
 *     same few short strings once per ~250+ ms sample tick -- not the
 *     unbounded-growth-in-a-tight-loop pattern that actually causes heap
 *     fragmentation on an ESP32. Rewriting every log/display call is a
 *     large, invasive change this environment cannot compile-test, for a
 *     risk this specific sketch does not actually have.
 *   - A literal runtime `enum class State { ... } + switch` dispatch was
 *     not implemented. setup() already *is* a linear one-shot sequence
 *     (BOOT -> INIT_I2C -> INIT_INA219 -> INIT_LORA -> READY, in that
 *     order); loop()'s recurring half is a sequence of clearly named
 *     phase functions (waitForNextSample/measureTelemetry/logSample/
 *     transmitSample) called in the same order a state diagram would
 *     specify. A hand-rolled switch/case with locals shared across cases
 *     is a common source of scope bugs in C++ that this environment
 *     cannot compile-check for; named functions achieve the same "no
 *     duplicated/nested init, one clear path" goal with far less risk.
 *
 * NOT compiled or flashed against real hardware in this environment (no
 * Arduino toolchain available) -- verify on your bench.
 */

// ---- Compile-time configuration --------------------------------------------
#define ENABLE_LORA                 1   // LoRa TX of the EXP5,... packet
#define ENABLE_OLED                 1   // onboard SSD1306 status display -- not required for the experiment
#define DEBUG_SERIAL                1   // extra INFO-level chatter beyond the CSV/boot-sequence lines
#define CSV_OUTPUT                  1   // the actual experiment data sink read by experiment5.capture --
                                         // leave this on; disabling it produces no experiment data at all

#define SAMPLE_INTERVAL_MS        250   // minimum spacing between samples
#define INA219_RETRIES              5   // fast retries at boot before falling back to the slow indefinite retry
#define INA219_RETRY_DELAY_MS     100
#define INA219_SLOW_RETRY_MS     2000   // once INA219_RETRIES is exhausted, retry this often, forever, until found
#define TOTAL_SAMPLES              100  // valid (successfully measured) samples per run, not attempts

// Change this before each voltage run (same convention as the original sender).
#define EXP5_LABEL "V3.9"

#define FW_VERSION                  "3.0.0"
#ifndef GIT_HASH
#define GIT_HASH                    "unknown"  // pass -DGIT_HASH=\"$(git rev-parse --short HEAD)\" at build time
#endif

// Optional GPIO marker pin -- pulses HIGH around each INA219 read so a
// logic analyzer/scope can align its trace to the exact sampling window.
// Set to -1 to disable.
// NOTE: GPIO17 is SDA_OLED on the Heltec WiFi LoRa 32 V3 (see
// pins_arduino.h) -- pulsing it would collide with the OLED's I2C bus, so
// the marker lives on GPIO4 (unused on this board).
#define GPIO_MARKER_PIN             4

#define BUFFER_SIZE                 128

#define RF_FREQUENCY                915000000  // Hz -- only used if ENABLE_LORA
#define TX_OUTPUT_POWER             5           // dBm
#define LORA_BANDWIDTH              0           // 0: 125 kHz
#define LORA_SPREADING_FACTOR       7           // SF7
#define LORA_CODINGRATE             1           // 4/5
#define LORA_PREAMBLE_LENGTH        8
#define LORA_SYMBOL_TIMEOUT         0
#define LORA_FIX_LENGTH_PAYLOAD_ON  false
#define LORA_IQ_INVERSION_ON        false

#include "LoRaWan_APP.h"
#include "Arduino.h"
#include <Wire.h>
#include <Adafruit_INA219.h>
#include <math.h>
#include "esp_timer.h"
#if ENABLE_OLED
#include "HT_SSD1306Wire.h"
#endif

char txpacket[BUFFER_SIZE];

unsigned long captureNumber = 0;   // valid samples captured so far this run
unsigned long totalAttempts = 0;   // valid + skipped (INA219_INVALID) attempts, diagnostic only
bool lora_idle = true;
unsigned long next_sample_due_ms = 0;

static RadioEvents_t RadioEvents;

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
#if ENABLE_OLED
SSD1306Wire oledDisplay(0x3c, 500000, SDA_OLED, SCL_OLED, GEOMETRY_128_64, RST_OLED);
bool oledReady = false;
#endif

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

#if ENABLE_OLED
// Redraws the OLED with the latest sample. A no-op if the display failed
// to initialize -- OLED problems must never affect the experiment itself.
void updateOLED(float voltage,
                float current,
                float power,
                const char *mode,
                unsigned long sample)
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
#endif

// Reads bus voltage/current/power. Returns false if *any* of the three
// underlying I2C register reads failed (Adafruit_INA219::success(),
// checked right after each read -- not a NaN check, see this file's header
// comment for why). On false, the values written to the output parameters
// are whatever the library left them as and must not be used.
bool readTelemetry(float &busVoltage_V, float &current_A, float &power_W) {
    busVoltage_V = ina219.getBusVoltage_V();
    bool ok = ina219.success();

    current_A = fabs(ina219.getCurrent_mA()) / 1000.0f;
    ok = ok && ina219.success();

    power_W = ina219.getPower_mW() / 1000.0f;
    ok = ok && ina219.success();

    return ok;
}

// Retries ina219.begin() up to INA219_RETRIES times (INA219_RETRY_DELAY_MS
// apart); if still not found, falls back to an indefinite, slow, visibly
// logged retry -- see this file's header comment for why this never
// silently halts but also never lets the experiment start against a
// sensor that was never actually found.
void initINA219OrRetryForever() {
    for (int attempt = 1; attempt <= INA219_RETRIES; attempt++) {
        if (ina219.begin()) {
            ina219.setCalibration_32V_2A();
            log_line(LogLevel::INFO, String("INA219 READY (attempt ") + attempt + "/" + INA219_RETRIES + ")");
            return;
        }
        log_line(LogLevel::WARN, String("INA219 init attempt ") + attempt + "/" + INA219_RETRIES + " failed");
        delay(INA219_RETRY_DELAY_MS);
    }

    log_line(LogLevel::ERROR, "INA219 not found after fast retries -- check wiring. Retrying every "
                                   + String(INA219_SLOW_RETRY_MS) + " ms until it's found; experiment starts automatically once it is.");
    unsigned long slow_attempt = INA219_RETRIES;
    while (true) {
        delay(INA219_SLOW_RETRY_MS);
        slow_attempt++;
        if (ina219.begin()) {
            ina219.setCalibration_32V_2A();
            log_line(LogLevel::INFO, String("INA219 READY (attempt ") + slow_attempt + ")");
            return;
        }
        log_line(LogLevel::WARN, String("INA219 still not found (attempt ") + slow_attempt + ")");
    }
}

void setup() {
    Serial.begin(115200);
    delay(2000);

    log_line(LogLevel::INFO, "===== EXPERIMENT 5 ANCHOR-STABILITY SENDER =====");
    log_line(LogLevel::INFO, String("firmware=") + FW_VERSION + " git=" + GIT_HASH + " build=" __DATE__ " " __TIME__);
    log_line(LogLevel::INFO, "BOOT");

    Mcu.begin(HELTEC_BOARD, SLOW_CLK_TPYE);

    // The onboard OLED's power rail (Vext) is not switched on by
    // Mcu.begin() on the WiFi LoRa 32 V3 -- Heltec's own V3 examples
    // (e.g. examples/LoRaBasic/LoRaSenderShow) drive it manually before
    // touching the display, so we do the same here. LOW == on for Vext on
    // this board. Only needed when the OLED is actually in use.
#if ENABLE_OLED
    pinMode(Vext, OUTPUT);
    digitalWrite(Vext, LOW);
    delay(100);
#endif

    // One explicit I2C bus init, before anything on it -- the OLED and the
    // INA219 share the same bus on this board.
    Wire.begin(SDA_OLED, SCL_OLED);
    log_line(LogLevel::INFO, "I2C READY");

#if ENABLE_OLED
    oledReady = oledDisplay.init();
    if (!oledReady) {
        log_line(LogLevel::WARN, "OLED initialization failed (non-fatal -- experiment continues without it)");
    } else {
        oledDisplay.clear();
        oledDisplay.setFont(ArialMT_Plain_10);
        oledDisplay.drawString(0, 0,  "EH-CLAP");
        oledDisplay.drawString(0, 15, "Experiment 5");
        oledDisplay.drawString(0, 30, "Starting...");
        oledDisplay.display();
        delay(1000);
    }
#endif

    DEVICE_ID = getDeviceID();
    log_line(LogLevel::INFO, String("device_id=") + DEVICE_ID);
    log_line(LogLevel::INFO, String("run_label=") + EXP5_LABEL);
    log_line(LogLevel::INFO, String("lora=") + (ENABLE_LORA ? "enabled" : "disabled"));
    log_line(LogLevel::INFO, String("oled=") + (ENABLE_OLED ? "enabled" : "disabled"));

    if (GPIO_MARKER_PIN >= 0) {
        pinMode(GPIO_MARKER_PIN, OUTPUT);
        digitalWrite(GPIO_MARKER_PIN, LOW);
    }

    initINA219OrRetryForever();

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
    log_line(LogLevel::INFO, "LORA READY");
#endif

    next_sample_due_ms = millis();
    log_line(LogLevel::INFO, "EXPERIMENT START");
}

// ---- loop() phases, called in this order ----------------------------------
// waitForNextSample -> measureTelemetry -> logSample -> transmitSample -> (repeat)
// See this file's header comment for why this is a sequence of named
// functions rather than a literal enum/switch state machine.

// True once SAMPLE_INTERVAL_MS has elapsed since the last sample AND (if
// LoRa is enabled) the previous sample's transmission has completed --
// non-blocking, so Radio.IrqProcess() below keeps servicing LoRa IRQs
// instead of being blocked out by a delay().
bool waitForNextSample() {
    if (!lora_idle) return false;
    if ((long)(millis() - next_sample_due_ms) < 0) return false;
    return true;
}

// Measures one sample. Returns true with busVoltage_V/current_A/power_W/
// duration_us populated on success. Returns false if the sensor could not
// be read even after one re-init attempt -- the caller must skip this
// sample entirely (see this file's header comment on why no CSV line is
// emitted for it rather than a fabricated one).
bool measureTelemetry(float &busVoltage_V, float &current_A, float &power_W, int64_t &duration_us) {
    if (GPIO_MARKER_PIN >= 0) digitalWrite(GPIO_MARKER_PIN, HIGH);
    int64_t sampleStart_us = esp_timer_get_time();

    bool ok = readTelemetry(busVoltage_V, current_A, power_W);

    int64_t sampleEnd_us = esp_timer_get_time();
    if (GPIO_MARKER_PIN >= 0) digitalWrite(GPIO_MARKER_PIN, LOW);

    if (!ok) {
        log_line(LogLevel::WARN, "INA219_RETRY -- re-checking sensor health for this sample");
        bool recovered = ina219.begin();
        if (recovered) {
            ina219.setCalibration_32V_2A();
            if (GPIO_MARKER_PIN >= 0) digitalWrite(GPIO_MARKER_PIN, HIGH);
            sampleStart_us = esp_timer_get_time();
            ok = readTelemetry(busVoltage_V, current_A, power_W);
            sampleEnd_us = esp_timer_get_time();
            if (GPIO_MARKER_PIN >= 0) digitalWrite(GPIO_MARKER_PIN, LOW);
        }
        if (!ok) {
            log_line(LogLevel::ERROR, "INA219_INVALID -- skipping this sample (not counted toward TOTAL_SAMPLES)");
            return false;
        }
    }

    duration_us = sampleEnd_us - sampleStart_us;
    return true;
}

void logSample(float busVoltage_V, float current_A, float power_W, int64_t duration_us, const char *authMode) {
    unsigned long timestamp_ms = millis();
    float duration_s = duration_us / 1.0e6f;
    float energy_J = power_W * duration_s;

#if ENABLE_OLED
    updateOLED(busVoltage_V, current_A, power_W, authMode, captureNumber);
#endif

#if DEBUG_SERIAL
    log_line(LogLevel::INFO,
        String("SAMPLE ") + captureNumber + "/" + TOTAL_SAMPLES +
        ": V=" + busVoltage_V + " A=" + current_A + " W=" + power_W +
        " mode=" + authMode + " dur_us=" + (long)duration_us);
#endif

#if CSV_OUTPUT
    // CSV protocol -- parsed by experiment5.capture.SerialVoltageSource.
    // Deliberately just telemetry: no RF confidence/BER/auth-mode/status
    // here (this board can't compute the former, and the parser has no
    // column for the latter) -- see this file's header comment.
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
#endif
}

void transmitSample(float busVoltage_V, float current_A, const char *authMode) {
#if ENABLE_LORA
    snprintf(
        txpacket,
        BUFFER_SIZE,
        "EXP5,%lu,%.2f,%.2f,%s,%s",
        captureNumber,
        busVoltage_V,
        current_A * 1000.0f,
        DEVICE_ID.c_str(),
        authMode
    );
    lora_idle = false;
    Radio.Send((uint8_t *)txpacket, strlen(txpacket));
#else
    (void)busVoltage_V;
    (void)current_A;
    (void)authMode;
    // No radio in flight -- proceed straight to the next capture.
#endif
}

void loop()
{
    if (captureNumber >= TOTAL_SAMPLES) {
        log_line(LogLevel::INFO, "===== EXPERIMENT COMPLETE =====");
        while (true) {
            delay(1000);
        }
    }

    if (waitForNextSample()) {
        totalAttempts++;

        float busVoltage_V, current_A, power_W;
        int64_t duration_us;
        if (measureTelemetry(busVoltage_V, current_A, power_W, duration_us)) {
            captureNumber++;
            const char *authMode = selectAuthMode(busVoltage_V);
            logSample(busVoltage_V, current_A, power_W, duration_us, authMode);
            transmitSample(busVoltage_V, current_A, authMode);
        }
        // On failure, measureTelemetry() already logged INA219_INVALID;
        // nothing else to do -- fall through and try again next tick.

        next_sample_due_ms = millis() + SAMPLE_INTERVAL_MS;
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
#if DEBUG_SERIAL
    log_line(LogLevel::INFO, "TX_OK");
#endif
    lora_idle = true;
}

//------------------------------------------------------------

void OnTxTimeout(void)
{
    txFailed++;
    Radio.Sleep();
    log_line(LogLevel::WARN, "TX_FAIL (timeout)");
    lora_idle = true;
}
#endif
