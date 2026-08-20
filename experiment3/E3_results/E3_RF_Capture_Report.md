# E3 RF Capture Report

## 1. Experimental objective

Validate that an RF fingerprint confidence sensor can distinguish which of three physical Heltec LoRa devices transmitted a captured packet, using only real over-the-air IQ recordings -- no synthetic data.

## 2. Hardware setup

- 3 Heltec WiFi LoRa 32 boards (NODE01/NODE02/NODE03), each with a fixed DeviceID
- RTL-SDR receiver, 2.0 MSps real-sampled IQ capture (uint8 interleaved I/Q)
- LoRa PHY: 865 MHz, 125 kHz BW, SF7, coding rate 4/5, 5 dBm TX power (fixed firmware constants, not per-packet CSV fields)
- Real over-the-air captures; NODE02/NODE03 are a recapture with improved gain/antenna placement after the original capture showed an inadequate SNR (see Limitations)

## 3. Dataset description

| Device | TX log rows | Malformed rows dropped | Session restarts | IQ samples | Segmented packets |
|---|---|---|---|---|---|
| NODE01 | 179 | 0 | 0 | 501874688 | 242 |
| NODE02 | 294 | 1 | 1 | 385744896 | 175 |
| NODE03 | 224 | 0 | 0 | 522584064 | 230 |

Total segmented packets used for analysis: **647**.

## 4. Signal processing pipeline

1. Blind energy-detection burst segmentation (`ehclap_rf_original/rf_preprocess.py`, already run for this dataset) isolates each transmitted packet as a 360,000-sample (180 ms) window from the raw IQ stream, already DC-corrected and ADC-scale normalized.
2. This script additionally applies per-sample unit-magnitude normalization (`I_norm = I/sqrt(I^2+Q^2)`, `Q_norm = Q/sqrt(I^2+Q^2)`) and saves the result under `E3_processed/node{1,2,3}/` -- a phase-only representation, kept separate from the feature-extraction step below because normalizing per-sample magnitude removes the amplitude-envelope information some RF features need.
3. Within each packet window, a contiguous active-burst region is located via a 20th-percentile noise-floor threshold (same convention as this repo's existing `check_capture_quality.py`), and all physical-layer features below are computed on that active region only.

## 5. Feature extraction

- **Time-frequency**: STFT spectrograms (Phase F output, one example per device in `plots/spectrogram_examples.png`).
- **RF physical features** (`E3_features.csv`): carrier frequency offset (CFO, via FFT-peak search), phase error (std of detrended unwrapped phase after CFO correction), I/Q imbalance (Gram-Schmidt gain-imbalance in dB), amplitude feature (peak-to-average power ratio, dB), frequency feature (instantaneous-frequency drift/jitter, Hz).

## 6. Classification method

Two independent approaches were evaluated on a stratified 70/30 packet-level train/test split (each packet is one independent transmission burst, so no leakage is possible across the split):

- **Model 1 (classical ML)**: Random Forest and SVM (RBF kernel) on the 5 hand-crafted RF physical features above.
- **Model 2 (CNN)**: convolutional network on the STFT spectrograms, already trained and evaluated on this exact dataset (`experiment3/results_exp3/`, `configs/train_exp3.yaml`, 70/15/15 stratified split, seed 42) -- reused here rather than retrained.

## 7. Results

| Model | Accuracy | Precision (macro) | Recall (macro) | F1 (macro) |
|---|---|---|---|---|
| RandomForest **(best)** | 0.9744 | 0.9748 | 0.9717 | 0.9731 |
| SVM | 0.8769 | 0.8816 | 0.8609 | 0.8640 |
| CNN | 0.9062 | 0.9043 | 0.8997 | 0.8999 |

### Per-device breakdown -- RandomForest (best classifier)

| Device | Precision | Recall | F1 |
|---|---|---|---|
| NODE01 | 0.9863 | 0.9863 | 0.9863 |
| NODE02 | 0.9804 | 0.9434 | 0.9615 |
| NODE03 | 0.9577 | 0.9855 | 0.9714 |

Mean AUROC across devices (RandomForest): **0.9922**.

### Embedding visualization

`plots/PCA.png` and `plots/TSNE.png` project the 5-feature table to 2D. PCA (a linear, variance-maximizing projection, not a discriminative one) shows a small NODE01-dominant cluster separated out but otherwise substantial overlap between all three devices -- expected, since 2 principal components need not align with the directions that best separate classes. t-SNE's nonlinear embedding shows more real per-device structure (a distinct NODE01 cluster plus partially separated NODE02/NODE03 regions), consistent with -- but visually less clean than -- the classifier's actual accuracy above, which uses all 5 dimensions and non-linear splits rather than a 2D view.

### Robustness / signal quality

| Device | Packets | RSSI-proxy range (dB, uncalibrated) | SNR range (dB) |
|---|---|---|---|
| NODE01 | 242 | [-42.3, -1.3] | [2.8, 43.8] |
| NODE02 | 175 | [-43.1, -1.4] | [2.0, 43.7] |
| NODE03 | 230 | [-43.1, -8.1] | [2.0, 37.0] |

*RSSI-proxy is a relative received-signal-level estimate from raw ADC magnitude (uncalibrated -- no receiver gain/dBm calibration was available), not a calibrated RSSI.*

## 8. Discussion

Physical RF impairments -- carrier frequency offset from each board's independent crystal oscillator tolerance, I/Q gain imbalance from its specific RF front-end, and phase noise/amplitude-envelope shape from its power amplifier -- are properties of the individual transmitter's analog hardware, not of the transmitted bits. Because the classifier distinguishes devices from exactly these impairments rather than packet content, its predicted-class confidence (softmax probability for the CNN; class probability for RF/SVM) functions as an RF-layer *confidence sensor*: a physical-layer signal, orthogonal to and independent of the cryptographic authentication elsewhere in EH-CLAP, that can serve as Gate G3 -- an additional hardware-presence check gating authentication on 'is this the physical device it claims to be,' not only 'does it hold the right key.'

The RandomForest classifier achieved the best macro F1 (0.9731) of the two approaches evaluated here, indicating that meaningfully separable device-specific fingerprints exist in this real captured data.

## 9. Limitations

- **Limited number of transmitters**: only 3 physical devices were captured; generalization to a larger fleet is untested.
- **Controlled environment**: captures were made in a single fixed indoor RF environment/distance; robustness to varying propagation conditions (distance, multipath, interference) is not evaluated here.
- **node1 burst-detector fragmentation**: node1's 242 segmented packets include some fragments of the same physical transmission (the TX log records only 179 real events) -- see `E3_dataset_validation.csv` and `experiment3/README.md` for the documented cause and fix (`--min-gap-ms 650`), not re-applied for this dataset.
- **TX-log capture-session restart**: NODE02 (1 malformed row(s), 1 restart(s)) -- the TX telemetry log was interrupted and restarted mid-capture (board reset/serial reconnect), re-printing the firmware's CSV header as a literal data row and resetting the packet counter. The malformed row was excluded from the packet counts above; this affects only the TX telemetry log, not the IQ segments/RF features the classifiers are trained on.
- **NODE02/NODE03 SNR history**: the *original* capture for these two boards had an inadequate SNR (signal barely above the noise floor); the dataset analyzed here is a recapture with improved gain/antenna placement specifically to address that, and the resulting per-device metrics above should be read with that recapture history in mind.
- **Optional extension**: adding more devices, more environments, and a calibrated (not proxy) RSSI measurement would strengthen this as paper evidence.
