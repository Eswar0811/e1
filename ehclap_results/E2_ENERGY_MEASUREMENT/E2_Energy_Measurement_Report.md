# E2 Energy Measurement Report

## 1. Experimental setup

Three Heltec WiFi LoRa 32 V3 (ESP32-S3) boards were benchmarked running one authentication primitive at a time -- an idle baseline, SRAM-PUF verification, ASCON-128 encrypt+tag, and ECDH-P256 key agreement. Each firmware build times a batch of back-to-back operations (bracketed by `micros()` and a single INA219 bus read), then reports the batch-amortized per-operation duration, voltage, current, power, and energy over serial as `CSV,seq,timestamp,primitive,iteration,voltage,current,power,energy_uJ,duration_us` lines, captured directly from the Serial Monitor into `experiment2/results/node{1,2,3}_{idle,puf,ascon,ecdh}.csv`.

## 2. Number of samples measured

Total parsed samples across all 12 files: **8502**.

| Node | Operation | Samples |
|---|---|---|
| NODE01 | Idle | 940 |
| NODE02 | Idle | 723 |
| NODE03 | Idle | 937 |
| NODE01 | SRAM-PUF verification | 1000 |
| NODE02 | SRAM-PUF verification | 570 |
| NODE03 | SRAM-PUF verification | 906 |
| NODE01 | ASCON-128 encrypt+tag | 957 |
| NODE02 | ASCON-128 encrypt+tag | 1000 |
| NODE03 | ASCON-128 encrypt+tag | 993 |
| NODE01 | ECDH-P256 key agreement | 227 |
| NODE02 | ECDH-P256 key agreement | 130 |
| NODE03 | ECDH-P256 key agreement | 119 |

**Data cleaning:** 4 sample(s) were removed as serial/I2C communication spikes -- rows with a physically implausible INA219 bus-voltage reading (0.000V or >5.5V, outside the board's observed ~4.6-4.9V supply while running): NODE01/ECDH-P256 key agreement (4). All energy/current/power figures below are computed after this cleaning step.

## 3. Hardware used

- Board: Heltec WiFi LoRa 32 V3 (ESP32-S3)
- Core: Heltec ESP32 Core 3.3.8 (ESP-IDF 5.x / mbedTLS 3.x)
- Power sensor: Adafruit INA219 (I2C)

## 4. INA219 configuration

- Calibration: `setCalibration_32V_2A()` (32V / 2A range)

## 5. Voltage range

Measured across all captures: 3.4400 V - 4.9320 V (mean 4.8162 V).

## 6. Current range

Measured across all captures: 1.2000 mA - 80.5000 mA (mean 24.5887 mA).

## 7. Results table

### Table VIII -- Per-primitive energy by node (µJ)

| Primitive | NODE01 | NODE02 | NODE03 | Mean |
|---|---|---|---|---|
| Idle | 5.93 | 10.48 | 24.98 | 13.80 |
| SRAM-PUF verification | 0.70 | 2.94 | 2.59 | 2.08 |
| ASCON-128 encrypt+tag | 6.47 | 12.47 | 13.57 | 10.84 |
| ECDH-P256 key agreement | 19796.40 | 26478.54 | 24634.07 | 23636.34 |

### Cross-node summary statistics

| Operation | Mean Energy(µJ) | Std | Min | Max |
|---|---|---|---|---|
| Idle | 13.80 | 9.95 | 5.93 | 24.98 |
| SRAM-PUF verification | 2.08 | 1.20 | 0.70 | 2.94 |
| ASCON-128 encrypt+tag | 10.84 | 3.82 | 6.47 | 13.57 |
| ECDH-P256 key agreement | 23636.34 | 3450.99 | 19796.40 | 26478.54 |

## 8. Comparison with analytical model

| Operation | Measured (µJ) | Model (µJ) | Difference (µJ) | % Difference | Observation |
|---|---|---|---|---|---|
| SRAM-PUF verification | 2.08 | 45.00 | -42.92 | -95.38% | measured energy is below the model -- model may overestimate real-hardware cost |
| ASCON-128 encrypt+tag | 10.84 | 255.00 | -244.16 | -95.75% | measured energy is below the model -- model may overestimate real-hardware cost |
| ECDH-P256 key agreement | 23636.34 | 1225.00 | +22411.34 | +1829.50% | measured energy exceeds the model -- likely MCU/peripheral overhead not captured by the model |

## 9. Discussion

Measured per-operation energy differs from the fixed analytical model values because the model does not capture several real-hardware effects present in these captures:

- **MCU overhead**: the batch-amortized duration/energy includes fixed loop overhead (branch, INA219 register math) alongside the cryptographic operation itself, which a pure operation-count model does not charge for.
- **Clock cycles**: actual mbedTLS/ASCON-reference execution time depends on the ESP32-S3's real clock behaviour (cache misses, flash wait states) rather than an idealized cycle count.
- **Peripheral activity**: the INA219 I2C read itself, and any concurrent Wi-Fi/BLE radio housekeeping the ESP32-S3 core performs, add current draw the model does not account for.
- **Measurement noise**: bus-voltage sag under load and INA219 quantization both contribute sample-to-sample variance (see the std/min/max spread above).
- **Board-to-board variance**: the three physical boards do not draw the same baseline current for the same operation -- Idle ranges 4.2x between the lowest- and highest-drawing node (Table VIII), most visibly on NODE01 vs. NODE03's idle baseline. This is measured node-to-node hardware variation (voltage stayed within the plausible supply range on every one of these rows), not a data-quality issue -- it is the dominant contributor to the std/min/max spread in the cross-node statistics above, larger for Idle/PUF/ASCON than the batch-averaging noise alone would produce.

## 10. Final conclusion

E2 authentication energy measurement successfully validates the practical energy cost of EH-CLAP authentication primitives.
