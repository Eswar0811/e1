/*
 * EH-CLAP v3 -- Experiment 4 real-hardware SRAM-PUF capture firmware.
 *
 * This is NOT sender_exp4.ino: that sketch *reconstructs* a PUF key against
 * provisioning_data.h, which today was baked from a synthetic SRAM model
 * (experiment4.crypto.puf.provision_device), not this board's real physical
 * SRAM -- see experiment4/crypto/provision_from_capture.py's docstring for
 * why that makes every real-hardware "checksum mismatch" expected, not a
 * bug. This sketch's only job is to dump the exact same 1024-byte region
 * sender_exp4.ino reconstructs against, raw, over several cold boots, so
 * experiment4.crypto.provision_from_capture can enroll against real data
 * instead.
 *
 * Adapted line-for-line from firmware/experiment1_sender/experiment1_sender.ino
 * (this repo's proven real-hardware SRAM-capture pipeline) -- same
 * ".noinit" technique, same power-on-reset gating, same serial protocol,
 * same CRC32. The only changes: SRAM_BYTES 512 -> 1024 (sender_exp4.ino's
 * puf_sram_region, not Experiment 1's own 512-byte region -- configs/
 * experiment4.yaml's puf.synthetic.memory_size_bytes) and the buffer name
 * matches sender_exp4.ino's puf_sram_region so it's unambiguous this is the
 * same physical region, not a coincidentally-same-sized different one.
 *
 * Cold-boot SRAM capture:
 *   - puf_sram_region lives in the ".noinit" linker section, so the startup
 *     code never zero-initializes it. On a genuine power-on reset, its
 *     contents (before this sketch writes anything to it) are whatever the
 *     physical SRAM cells settled to at power-up.
 *   - Only ESP_RST_POWERON is treated as a valid PUF read. Software resets,
 *     watchdog resets, and deep-sleep wakes are logged and ignored.
 *
 * Capture counting: deliberately does NOT persist a "captures done so far"
 * counter across power cycles, for the same reason experiment1_sender.ino
 * doesn't (see that file's header) -- every genuine power-on reset captures
 * and sends exactly one frame, unconditionally. The operator power-cycles
 * the board between captures; the host (experiment1.capture.SRAMCapture,
 * pointed at configs/experiment4_capture.yaml) assigns the authoritative
 * sequential capture index.
 *
 * Serial protocol (parsed by experiment1.capture.SerialSRAMSource, unchanged):
 *
 *     BEGIN_CAPTURE
 *     DEVICE_ID=<eFuse MAC, hex>
 *     TIMESTAMP=<ms since this boot>
 *     CAPTURE=<this boot's local capture counter -- informational only>
 *     FW_VERSION=<string>
 *     GIT_HASH=<string>
 *     BIT_LENGTH=<n>
 *     DATA_BEGIN
 *     <hex-encoded SRAM bytes, 32 bytes per line>
 *     DATA_END
 *     CRC32=<hex, of the raw SRAM bytes, verified again on the PC side>
 *     END_CAPTURE
 *
 * Every other line is a plain "INFO "/"WARN "/"ERROR " log line, skipped by
 * the host parser while it scans for BEGIN_CAPTURE.
 *
 * Usage once flashed:
 *   1. Fill in configs/experiment4_capture.yaml's serial.ports.<board>.
 *   2. ehclap-puf capture --config configs/experiment4_capture.yaml --board <board>
 *      (repeat: power-cycle the board once per capture, until enough boots
 *      are collected -- captures_per_board in that config, default 20).
 *   3. ehclap-exp4 provision-from-capture --capture-dir experiment4/raw/<board> --node-id <id>
 *      writes firmware/sender_exp4/provisioning_data.h from the real captures.
 *   4. Re-flash sender_exp4.ino (not this sketch) with the regenerated
 *      provisioning_data.h.
 *
 * NOT compiled or flashed against real hardware in this environment (no
 * Arduino toolchain available) -- verify on your bench.
 */

#include <Arduino.h>
#include <esp_system.h>
#include <esp_mac.h>
#include <cstring>

// ---- configuration -- must match sender_exp4.ino's puf_sram_region -------
#define BIT_LENGTH  8192  // 1024 bytes -- must match configs/experiment4.yaml: puf.synthetic.memory_size_bytes
#define SRAM_BYTES  (BIT_LENGTH / 8)
#define FW_VERSION  "1.0.0"
#ifndef GIT_HASH
// Pass -DGIT_HASH=\"$(git rev-parse --short HEAD)\" as a build flag (e.g.
// arduino-cli --build-property "build.extra_flags=-DGIT_HASH=\"...\"")
// to fill this in automatically; left as "unknown" otherwise.
#define GIT_HASH "unknown"
#endif

static_assert(SRAM_BYTES == 1024, "Unexpected SRAM buffer size -- BIT_LENGTH/8 no longer matches sender_exp4.ino's puf_sram_region (1024 bytes)");

// The reserved SRAM region -- named identically to sender_exp4.ino's own
// ".noinit" array so it's unambiguous this captures the same physical
// region that firmware later reconstructs a PUF key from.
__attribute__((section(".noinit"))) static uint8_t puf_sram_region[SRAM_BYTES];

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
    uint32_t crc = crc32_of(puf_sram_region, SRAM_BYTES);

    Serial.println("BEGIN_CAPTURE");
    Serial.printf("DEVICE_ID=%s\n", device_id.c_str());
    Serial.printf("TIMESTAMP=%lu\n", (unsigned long)millis());
    Serial.printf("CAPTURE=%lu\n", (unsigned long)session_capture_index);
    Serial.printf("FW_VERSION=%s\n", FW_VERSION);
    Serial.printf("GIT_HASH=%s\n", GIT_HASH);
    Serial.printf("BIT_LENGTH=%d\n", BIT_LENGTH);
    Serial.println("DATA_BEGIN");

    for (size_t i = 0; i < SRAM_BYTES; i++) {
        Serial.printf("%02X", puf_sram_region[i]);
        if ((i + 1) % 32 == 0) {
            Serial.println();
            yield();
            delay(1);
        }
    }

    Serial.println();
    Serial.println("DATA_END");
    Serial.printf("CRC32=%08X\n", crc);
    Serial.println("END_CAPTURE");

    Serial.flush(); // ensure everything leaves the USB buffer

    session_capture_index++;
}

void setup() {
    Serial.begin(115200);

    // Wait for USB enumeration rather than a fixed delay -- more reliable
    // across boards/hosts than an arbitrary delay(500).
    unsigned long serial_wait_start = millis();
    while (!Serial && millis() - serial_wait_start < 2000) {
        delay(10);
    }

    device_id = get_device_id();
    esp_reset_reason_t reason = esp_reset_reason();

    log_line(LogLevel::INFO, "===== EXPERIMENT 4 SRAM-PUF CAPTURE =====");
    log_line(LogLevel::INFO, String("firmware=") + FW_VERSION + " git=" + GIT_HASH + " build=" __DATE__ " " __TIME__);
    log_line(LogLevel::INFO, String("device_id=") + device_id);
    log_line(LogLevel::INFO, String("reset_reason=") + reset_reason_name(reason));

    if (!is_power_on_reset()) {
        log_line(
            LogLevel::WARN,
            "ignoring non-power-on reset (software reset / watchdog / deep-sleep wake) -- "
            "SRAM was never actually power-cycled, so it carries no fresh PUF entropy this boot"
        );
        return;
    }

    // puf_sram_region has not been touched by this sketch before this line --
    // this is the one genuine PUF read for this power cycle.
    log_line(LogLevel::INFO, "capturing SRAM region before any application writes");
    delay(3000);
    send_capture();
    

    log_line(
        LogLevel::INFO,
        "capture sent -- power-cycle the board for the next independent sample"
    );
}

void loop() {
    delay(1000); // nothing to do until the next power cycle
}
