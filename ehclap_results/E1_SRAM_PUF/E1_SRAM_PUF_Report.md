# E1 SRAM-PUF Report

## 1. Experimental setup

Three Heltec ESP32 devices (NODE01, NODE02, NODE03) were evaluated under cold power-cycle conditions. Each boot generated a 4096-bit SRAM response, captured over USB serial and validated against a firmware-computed CRC32 before analysis. Intra-device bit error rate (BER) was measured against each device's first cold-boot capture as the reference; inter-device Hamming distance (HD) was measured between the first captures of each device pair.

## 2. Number of captures

- NODE01: 51 boots
- NODE02: 49 boots
- NODE03: 52 boots

**Note:** boot counts differ between nodes ({'NODE01': 51, 'NODE02': 49, 'NODE03': 52}).

**Note:** NODE02 had fewer than 50 captures -- insufficient captures for recommended E1 validation. Analysis below proceeds with the available captures.

## 3. Reliability result

Average intra-device BER was 5.42% (std 0.28%), giving an average reliability of 94.58%.

| Device | Mean BER | Std BER | Reliability |
|---|---|---|---|
| NODE01 | 5.50% | 0.0027 | 94.50% |
| NODE02 | 5.33% | 0.0028 | 94.67% |
| NODE03 | 5.42% | 0.0028 | 94.58% |

## 4. Uniqueness result

The average inter-device Hamming distance was 50.11% (std 0.52%), indicating strong device uniqueness relative to the ideal 50% for independent PUF instances.

| Pair | Hamming Distance |
|---|---|
| NODE01-NODE02 | 50.71% |
| NODE01-NODE03 | 49.78% |
| NODE02-NODE03 | 49.85% |

## 5. Final conclusion

The measured SRAM-PUF characteristics satisfy the reliability and uniqueness requirements for EH-CLAP hardware authentication.
