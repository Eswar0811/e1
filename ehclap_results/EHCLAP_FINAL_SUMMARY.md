# EH-CLAP Final Experimental Validation

Consolidated results for all five EH-CLAP experiments (E1-E5). Every number
below is copied from the source CSV/JSON/report files listed under each
section — see `ehclap_results_manifest.txt` for checksums, and each
experiment's own folder for the full raw data, analysis, and plots.

## E1 SRAM-PUF

**Purpose:** Characterize the reliability (intra-device bit error rate) and
uniqueness (inter-device Hamming distance) of the SRAM-PUF on 3 real Heltec
ESP32 devices across repeated cold boots.

**Results:** 51/49/52 cold boots captured for NODE01/02/03 (4096-bit
responses, 0 CRC failures). NODE02's 49 boots fall slightly below the
50-boot recommended minimum; analysis proceeds on the available captures
per the source report.

**Key numbers:**
- Average intra-device BER: **5.42%** (reliability 94.58%)
- Average inter-device Hamming distance: **50.11%** (ideal for independent PUF instances is 50%)
- Per-node BER: NODE01 5.50%, NODE02 5.33%, NODE03 5.42%

## E2 Energy Measurement

**Purpose:** Measure real per-primitive energy/current/power on 3 Heltec
WiFi LoRa 32 V3 boards (INA219 bus sensor) for the four operations an
EH-CLAP device performs: idle, SRAM-PUF verification, ASCON-128 AEAD, and
ECDH-P256 key agreement.

**Results:** 8,502 samples parsed across 12 node x operation captures; 184
samples removed during cleaning (180 non-data lines, 4 voltage-spike
outliers on NODE01/ECDH).

**Measured energy per primitive (mean, uJ):**
| Primitive | Energy (uJ) |
|---|---|
| Idle | 13.80 |
| SRAM-PUF verification | 2.08 |
| ASCON-128 encrypt+tag | 10.84 |
| ECDH-P256 key agreement | 23,636.34 |

ECDH dominates per-operation cost by roughly 3 orders of magnitude over
SRAM-PUF/ASCON, motivating E5's tiered (L1/L2/L3) authentication design.
Measured SRAM-PUF/ASCON energy came in ~95% below a prior analytical model;
measured ECDH came in ~18x above it (likely uncaptured MCU/peripheral
overhead) — see `E2_model_comparison.csv`.

## E3 Real RF Capture

**Purpose:** Validate that RF physical-layer fingerprinting can distinguish
which of 3 physical Heltec LoRa devices transmitted a packet, using only
real over-the-air IQ captures (RTL-SDR, 2.0 MSps, 865 MHz).

**Results:** 647 segmented packets classified (NODE01=242, NODE02=175,
NODE03=230) using 5 RF physical features (CFO, phase error, I/Q imbalance,
amplitude, frequency drift) across three classifiers.

**Classifier performance:**
| Model | Accuracy | Precision | Recall | F1 |
|---|---|---|---|---|
| **RandomForest (best)** | **97.44%** | 97.48% | 97.17% | 97.31% |
| CNN | 90.63% | 90.43% | 89.97% | 89.99% |
| SVM | 87.69% | 88.16% | 86.09% | 86.40% |

Macro-average AUROC (RandomForest): **0.9922** (per-device: NODE01 0.9997,
NODE02 0.9833, NODE03 0.9937).

## E4 Public RF Evaluation

**Purpose:** Evaluate a baseline CNN and a CFO-based classifier on a real
public LoRa RF-fingerprinting dataset (LoRa_RFFI — Shen, Zhang & Marshall,
IEEE DataPort 2022, DOI 10.21227/qqt4-kz19), including calibration analysis
(ECE), as an external-validity check alongside E3's own-hardware capture.
The source zip (16.6GB) was corrupted (bad Zip64 offsets) and had to be
repaired before use.

**Results:** 30 devices, 15,000 train / 12,000 test packets. A lightweight
3-conv-layer CNN on channel-independent spectrograms (the dataset paper's
own preprocessing, reimplemented here) reached mean accuracy **8.20%**
(std 4.04%, 3 seeds) but macro-AUROC **0.7807** (std 0.086) and was poorly
calibrated (ECE 0.461). A CFO-based RandomForest baseline reached higher
raw accuracy, **30.33%** (std 0.0%), with lower macro-AUROC (0.7401,
std 0.0005). The two are significantly different (exact McNemar's test on
paired seed-0 predictions, p = 1.4e-274).

Investigating *why* CFO alone beats a CNN on accuracy surfaced a genuine,
documented finding rather than a bug: an independently implemented
dechirp CFO estimator works correctly (verified against the physics) but
correlates at only r=-0.04 with the dataset's own provided CFO field —
the distributed IQ samples have already been CFO-compensated as part of
the dataset's standard preprocessing, so the CFO classifier necessarily
consumes the dataset's metadata field rather than a self-derived estimate.
See `E4_PUBLIC_RF_DATASET/dataset_description.md` for the full derivation.

This baseline is deliberately lightweight (15 epochs, no augmentation, no
GPU tuning) and is not intended to match the source paper's own published
numbers — see `E4_RF_Public_Dataset_Report.md` -> Limitations.

## E5 Integrated Simulation

**Purpose:** Validate the full EH-CLAP protocol over a simulated 24-hour
energy-harvesting deployment — real NASA POWER solar irradiance driving a
supercapacitor, a Lyapunov drift-plus-penalty controller choosing between
3 authentication tiers (L1/L2/L3, energy costs taken directly from E2's
measured values), and 3 adversarial attack types, swept over 6 Lyapunov V
values.

**Results:** at the best V (0.01), 0 brownouts occurred over the full 24h
run; the Lyapunov controller's security utility (0.7829) sits between the
Always-L1 (0.0371, minimal energy/security) and Always-L3 (0.8221, maximal
energy/security) baselines while using less energy than both non-trivial
baselines (19.70 J vs. Fixed-threshold's 20.25 J and Always-L3's 22.30 J).

**Attack detection (1,000 attempts each):**
| Attack | Success | Detection Rate |
|---|---|---|
| RF Spoofing | 10 | 99.0% |
| PUF Cloning | 0 | 100.0% |
| Energy Manipulation | 39 | 96.1% |

RF-spoofing detection is derived directly from E3's measured AUROC
(1 - 0.9922 = 0.78% baseline success probability); PUF-cloning detection is
derived from E1's measured inter/intra-device statistics — i.e., E5's
attack model is grounded in E1/E3's real measurements, not independent
assumptions.
