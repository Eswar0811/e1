# Experiment 2 -- Benchmark Configuration

| Field | Value |
|---|---|
| Board | Heltec WiFi LoRa 32 V3 |
| MCU | ESP32-S3 |
| Firmware core | Heltec ESP32 Core 3.3.8 (ESP-IDF 5.x / mbedTLS 3.x) |
| Power monitor | Adafruit INA219 (I2C), `setCalibration_32V_2A()` |
| Supply voltage (measured) | 0.000-8.192 V (mean 4.815 V), as observed across real captures |
| Compiler / optimization level | not recorded (Arduino-ESP32 core default build settings) |
| Configured repetitions / warmup | 1000 / 100 (`experiment2_sender.ino`, one primitive per build) |
| Real captured sample counts | idle=2600, puf=2476, ascon=2950, ecdh=480 |
| Batch size per timed window | 100 operations (`BATCH`, amortizes `micros()`/I2C-read overhead) |
| Measurement method | One INA219 bus-voltage/current/power read bracketing each `BATCH`-operation timed window; per-operation energy = power x (batch duration / BATCH) |
| ECDH curve | secp256r1 (mbedTLS 3.x opaque `mbedtls_ecdh_context` API) |
| ASCON variant | Ascon-128 (`ascon_ref.cpp`, ported from the public-domain ascon-c reference) |
| SRAM-PUF primitive | `.noinit`-section cold-boot SRAM read (see `puf_simulation.synthetic.generator`) |
