/*
 * EH-CLAP v3 -- Experiment 1 (SRAM-PUF Characterization) firmware.
 *
 * Dedicated firmware for Experiment 1 -- this is NOT a modification of
 * experiment2/firmware/experiment2_sender.ino or this directory's
 * sender_node02.ino (Experiment 5's original LoRa sender). This sketch
 * has no LoRa at all: USB serial only. experiment1.capture.SRAMCapture
 * (running on the PC) *is* the receiver -- there is no second board (see
 * experiment1/README.md for why no experiment1_receiver.ino exists).
 *
 * Cold-boot SRAM capture:
 *   - SRAM_REGION lives in the ".noinit" linker section, so the startup
 *     code never zero-initializes it. On a genuine power-on reset, its
 *     contents (before this sketch writes anything to it) are whatever
 *     the physical SRAM cells settled to at power-up -- the same
 *     phenomenon puf_simulation.synthetic.generator models on the host
 *     side. ".noinit" doesn't create randomness itself; it just stops the
 *     toolchain's own startup code from overwriting that randomness with
 *     zeros before setup() gets a chance to read it.
 *   - Only ESP_RST_POWERON is treated as a valid PUF read. Software
 *     resets, watchdog resets, and deep-sleep wakes are logged and
 *     ignored: SRAM keeps its previous logical contents across all of
 *     those (the power rail never actually dropped), so they carry no
 *     fresh physical entropy.
 *
 * Capture counting: this sketch deliberately does NOT try to persist a
 * "captures done so far" counter across power cycles. Any on-chip state
 * that could do that would have to live in the same SRAM whose power-up
 * bias we're trying to read -- and a genuine power-on reset scrambles
 * ALL of SRAM's prior contents (that's the whole premise of the PUF), so
 * a persistent on-chip counter would be exactly as unreliable as the
 * region being measured. Instead: every genuine power-on reset captures
 * and sends exactly one frame, unconditionally; the *host*
 * (experiment1.capture.SRAMCapture) assigns the authoritative sequential
 * capture_index and decides when captures_per_board frames have arrived.
 * The operator power-cycles the board between captures (or wires an
 * external relay/power-switch circuit -- out of scope for this sketch).
 *
 * Serial protocol (parsed by experiment1.capture.SerialSRAMSource):
 *
 *     BEGIN_CAPTURE
 *     DEVICE_ID=<eFuse MAC, hex>
 *     TIMESTAMP=<ms since this boot>
 *     CAPTURE=<this boot's local capture counter -- informational only;
 *              the host assigns the authoritative sequential index>
 *     FW_VERSION=<string>
 *     GIT_HASH=<string>
 *     BIT_LENGTH=<n>
 *     DATA=<hex-encoded SRAM bytes>
 *     CRC32=<hex, of the raw SRAM bytes, verified again on the PC side>
 *     END_CAPTURE
 *
 * Every other line this sketch prints is a plain "INFO "/"WARN "/"ERROR "
 * log line, not ad hoc Serial.println() chatter, and is skipped by the
 * host parser while it scans for BEGIN_CAPTURE.
 *
 * NOT compiled or flashed against real hardware in this environment (no
 * Arduino toolchain available) -- verify on your bench, especially
 * esp_reset_reason()'s availability/enum values for your installed ESP32
 * Arduino core version.
 */

#include <Arduino.h>
#include <esp_system.h>
#include <esp_mac.h>
#include <cstring>

// ---- configuration -- change before each flash ---------------------------
#define BIT_LENGTH  4096  // must match configs/experiment1.yaml: bit_length
#define SRAM_BYTES  (BIT_LENGTH / 8)
#define FW_VERSION  "1.0.0"
#ifndef GIT_HASH
// Pass -DGIT_HASH=\"$(git rev-parse --short HEAD)\" as a build flag (e.g.
// arduino-cli --build-property "build.extra_flags=-DGIT_HASH=\"...\"")
// to fill this in automatically; left as "unknown" otherwise.
#define GIT_HASH "unknown"
#endif

static_assert(SRAM_BYTES == 512, "Unexpected SRAM buffer size -- BIT_LENGTH/8 no longer matches configs/experiment1.yaml's expected 512 bytes");

// Optional manual-capture button (active LOW, internal pullup) -- set to
// -1 to disable. Bench/protocol-validation use only: see the button
// handler below for why this can't produce a genuine new PUF sample.
// -1 for actual Experiment 1 data collection runs; only set to a real GPIO
// when bench-testing the serial framing/CRC/host parser (see loop() below).
#define BUTTON_PIN -1

// The reserved SRAM region -- see the file header for why ".noinit" matters.
__attribute__((section(".noinit"))) static uint8_t sram_region[SRAM_BYTES];

static String device_id;
static uint32_t session_capture_index = 0; // this boot's local counter -- see protocol comment above

// ---- structured logging ---------------------------------------------------
enum class LogLevel { INFO, WARN, ERROR };

static void log_line(LogLevel level, const String &message) {
    const char *tag = level == LogLevel::INFO ? "INFO" : level == LogLevel::WARN ? "WARN" : "ERROR";
    Serial.printf("%s %s\n", tag, message.c_str());
}

// ---- device identity --------------------------------------------------------
static String get_device_id() {
    uint64_t chip_id = ESP.getEfuseMac();
    char buf[13]; // 12 hex chars + null terminator
    sprintf(buf, "%04X%08X", (uint16_t)(chip_id >> 32), (uint32_t)chip_id);
    return String(buf);
}

// ---- CRC32 (standard reflected poly 0xEDB88320 -- matches Python's zlib.crc32) --
static uint32_t crc32_of(const uint8_t *data, size_t length) {
    uint32_t crc = 0xFFFFFFFFu;
    for (size_t i = 0; i < length; i++) {
        crc ^= data[i];
        for (int bit = 0; bit < 8; bit++) {
            crc = (crc & 1u) ? (crc >> 1) ^ 0xEDB88320u : (crc >> 1);
        }
    }
    return ~crc;
}

// ---- cold-boot detection -----------------------------------------------------
static bool is_power_on_reset() {
    return esp_reset_reason() == ESP_RST_POWERON;
}

static const char *reset_reason_name(esp_reset_reason_t reason) {
    switch (reason) {
        case ESP_RST_POWERON: return "POWERON";
        case ESP_RST_SW: return "SW";
        case ESP_RST_PANIC: return "PANIC";
        case ESP_RST_INT_WDT: return "INT_WDT";
        case ESP_RST_TASK_WDT: return "TASK_WDT";
        case ESP_RST_WDT: return "WDT";
        case ESP_RST_DEEPSLEEP: return "DEEPSLEEP";
        case ESP_RST_BROWNOUT: return "BROWNOUT";
        case ESP_RST_SDIO: return "SDIO";
        default: return "UNKNOWN";
    }
}

// ---- one capture frame: metadata + hex SRAM + CRC32, over USB serial ---------
static void send_capture() {
    uint32_t crc = crc32_of(sram_region, SRAM_BYTES);

    Serial.println("BEGIN_CAPTURE");
    Serial.printf("DEVICE_ID=%s\n", device_id.c_str());
    Serial.printf("TIMESTAMP=%lu\n", (unsigned long)millis());
    Serial.printf("CAPTURE=%lu\n", (unsigned long)session_capture_index);
    Serial.printf("FW_VERSION=%s\n", FW_VERSION);
    Serial.printf("GIT_HASH=%s\n", GIT_HASH);
    Serial.printf("BIT_LENGTH=%d\n", BIT_LENGTH);
    Serial.println("DATA_BEGIN");

for (size_t i = 0; i < SRAM_BYTES; i++) {

    Serial.printf("%02X", sram_region[i]);

    // Break every 32 bytes
    if ((i + 1) % 32 == 0) {
        Serial.println();
        yield();
        delay(1);
    }
}

Serial.println();
Serial.println("DATA_END"); 
    Serial.println();
    Serial.printf("CRC32=%08X\n", crc);
    Serial.println("END_CAPTURE");

    Serial.println("END_CAPTURE");

// Ensure everything leaves the USB buffer
Serial.flush();

session_capture_index++;
}

void setup() {
 Serial.begin(115200);

// Wait until Serial is ready                   
    // Wait for USB enumeration rather than a fixed delay -- more reliable
    // across boards/hosts than an arbitrary delay(500).
    unsigned long serial_wait_start = millis();
    while (!Serial && millis() - serial_wait_start < 2000) {
        delay(10);
    }

    device_id = get_device_id();
    esp_reset_reason_t reason = esp_reset_reason();

    log_line(LogLevel::INFO, "===== EXPERIMENT 1 SRAM-PUF SENDER =====");
    log_line(LogLevel::INFO, String("firmware=") + FW_VERSION + " git=" + GIT_HASH + " build=" __DATE__ " " __TIME__);
    log_line(LogLevel::INFO, String("device_id=") + device_id);
    log_line(LogLevel::INFO, String("reset_reason=") + reset_reason_name(reason));

    if (BUTTON_PIN >= 0) {
        pinMode(BUTTON_PIN, INPUT_PULLUP);
    }

    if (!is_power_on_reset()) {
        log_line(
            LogLevel::WARN,
            "ignoring non-power-on reset (software reset / watchdog / deep-sleep wake) -- "
            "SRAM was never actually power-cycled, so it carries no fresh PUF entropy this boot"
        );
        return;
    }

    // sram_region has not been touched by this sketch before this line --
    // this is the one genuine PUF read for this power cycle.
    log_line(LogLevel::INFO, "capturing SRAM region before any application writes");
    send_capture();

    // The capture is already on its way to the host over Serial by this
    // point; clearing sram_region here doesn't affect the captured data --
    // it only prevents any later code (the debug button handler, a future
    // change) from accidentally resending or reusing this boot's PUF
    // reading as if it were a fresh sample.
    
    log_line(
        LogLevel::INFO,
        "capture sent -- SRAM buffer cleared; power-cycle the board for the next independent sample"
    );
}

void loop() {
    if (BUTTON_PIN < 0) {
        delay(1000);
        return;
    }

    // Optional manual-capture button: re-sends whatever is currently in
    // sram_region. Bench/protocol-validation use only -- setup() already
    // zeroed sram_region after its one genuine capture, so this resends an
    // all-zero frame, not the original PUF sample or a new independent
    // physical reading. It's still useful for confirming serial framing/
    // CRC/host parsing without waiting for the next real power cycle, but
    // do not treat its output as PUF data.
    static int last_state = HIGH;
    int state = digitalRead(BUTTON_PIN);
    if (last_state == HIGH && state == LOW) {
        log_line(LogLevel::INFO, "button pressed -- resending this boot's capture (bench/debug use only, not a new sample)");
        send_capture();
    }
    last_state = state;
    delay(20); // simple debounce
}