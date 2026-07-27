/*
 * EH-CLAP v3 -- Experiment 2 (Per-Primitive Energy Measurement) firmware.
 *
 * Board:  Heltec WiFi LoRa 32 V3
 * Core:   Heltec ESP32 Core 3.3.8 (ESP-IDF 5.x / mbedTLS 3.x)
 *
 * Duplicated and adapted from firmware/sender_node02.ino (the Experiment 5
 * voltage-vs-auth-mode LoRa sender): same board bring-up (INA219, device
 * ID, Serial), but loop() no longer sends LoRa packets -- it times and
 * power-samples ONE authentication primitive per build, streaming results
 * in the exact CSV column order experiment2.models.FIELDS expects
 * (seq, timestamp, primitive, iteration, voltage, current, power,
 * energy_uJ, duration_us), so a captured Serial log can be pasted straight
 * into experiment2/results/<primitive>.csv. LoRa/RadioLib is intentionally
 * not used here -- Experiment 2 only measures the primitives themselves.
 *
 * Build one primitive at a time -- set EXP2_PRIMITIVE below, flash,
 * capture the "CSV," lines from the Serial Monitor (115200 baud). This
 * mirrors experiment2's `ehclap-energy benchmark --primitive <name>`
 * split, and GPIO_TIMING_PIN toggling HIGH/LOW around every timed batch is
 * exactly what experiment2.logger.GPIOTimingWindow's (currently stubbed)
 * begin()/end() are meant to drive on the host side -- wire a logic
 * analyzer to this pin to independently verify authTime_s.
 *
 * ECDH: uses mbedTLS 3.x's opaque mbedtls_ecdh_context API exclusively
 * (mbedtls_ecdh_setup / make_public / read_public / calc_secret) -- no
 * direct access to ctx.grp / ctx.d / ctx.Q, which are only reachable when
 * MBEDTLS_ECDH_LEGACY_CONTEXT is defined and are NOT available in the
 * Heltec ESP32 core's mbedTLS build.
 *
 * ASCON: crypto_aead_encrypt() (declared in crypto_aead.h, implemented in
 * ascon_ref.cpp/ascon_ref.h -- ordinary sketch tabs, no nested source
 * tree) is a line-for-line port of the public-domain (CC0) ascon-c
 * reference implementation -- upstream https://github.com/ascon/ascon-c,
 * tag v1.2.6.1, path crypto_aead/ascon128v12/ref. Verified against that
 * variant's official NIST-LWC known-answer-test vector before porting.
 * See ascon_ref.h/ascon_ref.cpp's header comments for exactly what was
 * renamed vs. left untouched.
 */

#include "Arduino.h"
#include <Wire.h>
#include <Adafruit_INA219.h>
#include <math.h>
#include <string.h>

#include "mbedtls/ecdh.h"
#include "mbedtls/ecp.h"
#include "mbedtls/entropy.h"
#include "mbedtls/ctr_drbg.h"

#include "crypto_aead.h"  // ascon_ref.cpp's crypto_aead_encrypt()

#define GPIO_TIMING_PIN      17     // matches configs/experiment2.yaml: timing.gpio.pin

#define PRIM_IDLE   0
#define PRIM_PUF    1
#define PRIM_ASCON  2
#define PRIM_ECDH   3

// Change this before each flash -- one primitive benchmarked per build.
#define EXP2_PRIMITIVE PRIM_ECDH
#if EXP2_PRIMITIVE == PRIM_IDLE
#define EXP2_PRIMITIVE_NAME "idle"
#elif EXP2_PRIMITIVE == PRIM_PUF
#define EXP2_PRIMITIVE_NAME "puf"
#elif EXP2_PRIMITIVE == PRIM_ASCON
#define EXP2_PRIMITIVE_NAME "ascon"
#elif EXP2_PRIMITIVE == PRIM_ECDH
#define EXP2_PRIMITIVE_NAME "ecdh"
#endif

#define REPETITIONS   1000   // configs/experiment2.yaml: repetitions
#define WARMUP        100    // configs/experiment2.yaml: warmup
#define BATCH         100    // operations timed together per sample

String DEVICE_ID;
Adafruit_INA219 ina219;
static unsigned long iterationCount = 0;

// Running stats accumulated over the measured (non-warmup) iterations.
static double totalEnergy = 0, totalTime = 0;
static double sumSqEnergy = 0, sumSqTime = 0;
static double minEnergy = 1e18, maxEnergy = -1e18;
static double minTime = 1e18, maxTime = -1e18;

// --------------------------------------------------------------------
// Idle baseline
// --------------------------------------------------------------------
static void primitive_idle() {
    delayMicroseconds(100);
}

// --------------------------------------------------------------------
// SRAM-PUF read
// --------------------------------------------------------------------
// Real SRAM-PUF technique: a buffer placed in the ".noinit" linker
// section is NOT zero-initialized by the startup code, so its contents on
// first read after a cold boot (power-cycle -- NOT a Serial-monitor soft
// reset) reflect the SRAM cells' physical power-up bias, the same
// phenomenon puf_simulation.synthetic.generator models on the host side.
__attribute__((section(".noinit"))) static uint8_t puf_sram[256];

static void primitive_puf() {
    // The "read" is the operation being timed. A volatile accumulator
    // stops the compiler from optimizing the loop away entirely.
    volatile uint8_t sink = 0;
    for (size_t i = 0; i < sizeof(puf_sram); i++) {
        sink ^= puf_sram[i];
    }
    (void)sink;
}

// --------------------------------------------------------------------
// ASCON-128 encrypt+tag -- ascon_ref.cpp's crypto_aead_encrypt().
// Buffer sizes come straight from crypto_aead.h (CRYPTO_KEYBYTES,
// CRYPTO_NPUBBYTES, CRYPTO_ABYTES), matching configs/experiment2.yaml's
// ascon.key_size_bytes/nonce_size_bytes/plaintext_size_bytes/
// associated_data_size_bytes.
// --------------------------------------------------------------------
static uint8_t ascon_key[CRYPTO_KEYBYTES];
static uint8_t ascon_nonce[CRYPTO_NPUBBYTES];
static uint8_t ascon_ad[16];
static uint8_t ascon_plaintext[64];
static uint8_t ascon_ciphertext[64 + CRYPTO_ABYTES];

static void primitive_ascon() {
    unsigned long long ascon_clen;
    crypto_aead_encrypt(ascon_ciphertext, &ascon_clen,
                         ascon_plaintext, sizeof(ascon_plaintext),
                         ascon_ad, sizeof(ascon_ad),
                         nullptr, ascon_nonce, ascon_key);
}

// --------------------------------------------------------------------
// ECDH-P256 key agreement -- mbedTLS 3.x opaque mbedtls_ecdh_context API
// only (mbedtls_ecdh_setup/make_public/read_public/calc_secret). This is
// the same interface mbedTLS's own TLS 1.2/1.3 handshake code uses, so it
// stays valid regardless of whether the installed core's mbedTLS build
// exposes MBEDTLS_ECDH_LEGACY_CONTEXT.
// --------------------------------------------------------------------
static mbedtls_entropy_context entropy_ctx;
static mbedtls_ctr_drbg_context drbg_ctx;

// A fixed "peer" public key (serialized once at boot) that every timed
// primitive_ecdh() call agrees a fresh local ephemeral key against. Peer
// key *generation* is not part of the "key agreement" primitive being
// measured (mirrors experiment2.benchmarks.ECDHBenchmark's pooled peer
// keys on the host) -- only the local keygen + shared-secret compute is.
static uint8_t peer_pub_buf[128];
static size_t  peer_pub_len;

static void setup_ecdh() {
    mbedtls_entropy_init(&entropy_ctx);
    mbedtls_ctr_drbg_init(&drbg_ctx);

    const char *pers = "exp2-ecdh";
    int ret = mbedtls_ctr_drbg_seed(&drbg_ctx, mbedtls_entropy_func, &entropy_ctx,
                                     (const unsigned char *)pers, strlen(pers));
    if (ret != 0) {
        Serial.printf("mbedtls_ctr_drbg_seed failed: -0x%04x\n", (unsigned)-ret);
        while (true) delay(1000);
    }

    mbedtls_ecdh_context peer_ctx;
    mbedtls_ecdh_init(&peer_ctx);
    ret = mbedtls_ecdh_setup(&peer_ctx, MBEDTLS_ECP_DP_SECP256R1);
    if (ret == 0) {
        ret = mbedtls_ecdh_make_public(&peer_ctx, &peer_pub_len, peer_pub_buf, sizeof(peer_pub_buf),
                                        mbedtls_ctr_drbg_random, &drbg_ctx);
    }
    mbedtls_ecdh_free(&peer_ctx);

    if (ret != 0) {
        Serial.printf("ECDH peer keygen failed: -0x%04x\n", (unsigned)-ret);
        while (true) delay(1000);
    }
}

static void primitive_ecdh() {
    // Fresh ephemeral local key + the shared-secret computation against
    // the fixed peer public key, timed together as one "key agreement"
    // operation -- entirely through the opaque context API.
    mbedtls_ecdh_context ctx;
    mbedtls_ecdh_init(&ctx);
    mbedtls_ecdh_setup(&ctx, MBEDTLS_ECP_DP_SECP256R1);

    uint8_t own_pub[128];
    size_t  own_pub_len;
    mbedtls_ecdh_make_public(&ctx, &own_pub_len, own_pub, sizeof(own_pub),
                              mbedtls_ctr_drbg_random, &drbg_ctx);

    mbedtls_ecdh_read_public(&ctx, peer_pub_buf, peer_pub_len);

    uint8_t shared_secret[128];
    size_t  shared_len;
    mbedtls_ecdh_calc_secret(&ctx, &shared_len, shared_secret, sizeof(shared_secret),
                              mbedtls_ctr_drbg_random, &drbg_ctx);

    mbedtls_ecdh_free(&ctx);
}

// --------------------------------------------------------------------

static void runOperation() {
#if EXP2_PRIMITIVE == PRIM_IDLE
    primitive_idle();
#elif EXP2_PRIMITIVE == PRIM_PUF
    primitive_puf();
#elif EXP2_PRIMITIVE == PRIM_ASCON
    primitive_ascon();
#elif EXP2_PRIMITIVE == PRIM_ECDH
    primitive_ecdh();
#endif
}

String getDeviceID() {
    uint64_t chipId = ESP.getEfuseMac();
    char deviceId[13]; // 12 hex chars + null terminator
    sprintf(deviceId, "%04X%08X", (uint16_t)(chipId >> 32), (uint32_t)chipId);
    return String(deviceId);
}

void setup() {
    Serial.begin(115200);
    delay(2000);
    Serial.println("===== EXPERIMENT 2 PRIMITIVE BENCHMARK STARTED =====");

    DEVICE_ID = getDeviceID();
    Serial.print("Device ID: ");
    Serial.println(DEVICE_ID);
    Serial.print("Primitive: ");
    Serial.println(EXP2_PRIMITIVE_NAME);

    pinMode(GPIO_TIMING_PIN, OUTPUT);
    digitalWrite(GPIO_TIMING_PIN, LOW);

    Wire.begin();
    if (!ina219.begin()) {
        Serial.println("INA219 not found. Check wiring.");
        while (1) {
            delay(1000);
        }
    }
    ina219.setCalibration_32V_2A();
    Serial.println("INA219 ready");

    Serial.println();
    Serial.println("========== CONFIG ==========");
    Serial.print("Primitive : ");
    Serial.println(EXP2_PRIMITIVE_NAME);
    Serial.print("Warmup    : ");
    Serial.println(WARMUP);
    Serial.print("Iterations: ");
    Serial.println(REPETITIONS);
    Serial.print("Batch Size: ");
    Serial.println(BATCH);
    Serial.println("============================");

    randomSeed(esp_random());
    for (size_t i = 0; i < sizeof(ascon_key); i++)       ascon_key[i] = (uint8_t)random(256);
    for (size_t i = 0; i < sizeof(ascon_nonce); i++)     ascon_nonce[i] = (uint8_t)random(256);
    for (size_t i = 0; i < sizeof(ascon_ad); i++)        ascon_ad[i] = (uint8_t)random(256);
    for (size_t i = 0; i < sizeof(ascon_plaintext); i++) ascon_plaintext[i] = (uint8_t)random(256);

#if EXP2_PRIMITIVE == PRIM_ECDH
    setup_ecdh();
#endif

    Serial.printf("Warmup: %d iterations (unmeasured)\n", WARMUP);
    for (int i = 0; i < WARMUP; i++) {
        runOperation();
    }

    Serial.printf("Measuring: %d iterations\n", REPETITIONS);
    // Header matches experiment2.models.FIELDS exactly.
    Serial.println("CSV,seq,timestamp,primitive,iteration,voltage,current,power,energy_uJ,duration_us");
}

void loop() {
    if (iterationCount >= REPETITIONS) {
        double mean_time = totalTime / REPETITIONS;
        double mean_energy = totalEnergy / REPETITIONS;
        double var_time = (sumSqTime / REPETITIONS) - (mean_time * mean_time);
        double var_energy = (sumSqEnergy / REPETITIONS) - (mean_energy * mean_energy);
        double std_time = sqrt(var_time > 0 ? var_time : 0);
        double std_energy = sqrt(var_energy > 0 ? var_energy : 0);

        Serial.println();
        Serial.println("========== SUMMARY ==========");
        Serial.print("Primitive       : ");
        Serial.println(EXP2_PRIMITIVE_NAME);
        Serial.print("Samples         : ");
        Serial.println(REPETITIONS);
        Serial.print("Avg Time (us)   : ");
        Serial.println(mean_time);
        Serial.print("Min Time (us)   : ");
        Serial.println(minTime);
        Serial.print("Max Time (us)   : ");
        Serial.println(maxTime);
        Serial.print("StdDev Time (us): ");
        Serial.println(std_time);
        Serial.print("Avg Energy (uJ) : ");
        Serial.println(mean_energy);
        Serial.print("Min Energy (uJ) : ");
        Serial.println(minEnergy);
        Serial.print("Max Energy (uJ) : ");
        Serial.println(maxEnergy);
        Serial.print("StdDev Energy   : ");
        Serial.println(std_energy);
        Serial.println("==============================");

        while (true)
            delay(1000);
    }

    digitalWrite(GPIO_TIMING_PIN, HIGH);
    unsigned long opStart_us = micros();
    for (int i = 0; i < BATCH; i++) {
        runOperation();
    }
    unsigned long opEnd_us = micros();
    digitalWrite(GPIO_TIMING_PIN, LOW);

    // Single INA219 read bracketing the batch (same approximation the
    // Experiment 5 sender uses) -- crypto-primitive durations are far
    // shorter than the INA219's ~1 kHz I2C read rate can resolve
    // internally, so one sample's instantaneous power stands in for the
    // (unmeasurable at this timescale) true power trace. Batching BATCH
    // operations per timed window amortizes micros()/I2C-read overhead
    // down to a per-operation figure.
    float busVoltage_V = ina219.getBusVoltage_V();
    float current_A    = fabs(ina219.getCurrent_mA()) / 1000.0f;
    float power_W       = ina219.getPower_mW() / 1000.0f;

    float batchDuration_s = (opEnd_us - opStart_us) / 1000000.0f;
    float duration_us = (batchDuration_s / BATCH) * 1000000.0f;
    float energy_uJ    = (power_W * batchDuration_s * 1000000.0f) / BATCH;

    unsigned long timestamp = millis();

    Serial.print("CSV,");
    Serial.printf(
        "%lu,%lu,%s,%lu,%.4f,%.6f,%.6f,%.6f,%.6f\n",
        iterationCount,
        timestamp,
        EXP2_PRIMITIVE_NAME,
        iterationCount,
        busVoltage_V,
        current_A,
        power_W,
        energy_uJ,
        duration_us
    );

    totalEnergy += energy_uJ;
    totalTime += duration_us;
    sumSqEnergy += (double)energy_uJ * (double)energy_uJ;
    sumSqTime += (double)duration_us * (double)duration_us;
    if (energy_uJ < minEnergy) minEnergy = energy_uJ;
    if (energy_uJ > maxEnergy) maxEnergy = energy_uJ;
    if (duration_us < minTime) minTime = duration_us;
    if (duration_us > maxTime) maxTime = duration_us;

    iterationCount++;
}
