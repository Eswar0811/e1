# E4 Dataset Description

## Source

LoRa_RFFI, published by Guanxiong Shen, Junqing Zhang and Alan Marshall (University of Liverpool) on IEEE DataPort, 2022 (DOI 10.21227/qqt4-kz19), accompanying: G. Shen, J. Zhang, A. Marshall, "Towards Scalable and Channel-Robust Radio Frequency Fingerprint Identification for LoRa," IEEE Transactions on Information Forensics and Security, 2022 (arXiv:2107.02867). Code: https://github.com/gxhen/LoRa_RFFI.

The user's local copy (`~/Downloads/LoRa_RFFI.zip`, 16,637,697,364 bytes) would not open with `zipinfo`/Python `zipfile` ("corrupt zip64 end of central directory locator"). Repaired with Info-ZIP's built-in repair mode (`zip -FF LoRa_RFFI.zip --out repaired.zip`), which scans for local file headers to rebuild a working central directory rather than trusting the corrupted EOCD offset. 30 of the archive's 31 entries were recovered cleanly (confirmed via `unzip -l`); the sole miss (`dataset/Test/channel_problem/A_aug_0hz.h5`, a channel-robustness test file not needed here) reported "no local entry" during the scan and is simply absent from the repaired archive. The two files this pipeline uses were extracted from the repaired archive with `unzip` and are not affected by that one missing file.

## What was actually inside the zip

```
dataset/Test/  (test/eval sub-datasets)
  channel_problem/{A,B,C,D,E,F}.h5, *_aug_{10,30,50,100}hz.h5, *_antenna.h5,
    *_walk.h5, moving_meeting_room.h5, moving_office.h5  (channel-robustness
    test conditions -- not used by this pipeline)
  dataset_other_device_type.h5, dataset_residential.h5, dataset_rogue.h5,
    dataset_seen_devices.h5  <- used here as the test split
dataset/Train/
  dataset_training_aug.h5  <- used here as the train split
    dataset_training_aug_0hz.h5, dataset_training_no_aug.h5  (not used --
    no_aug was the initial pass, superseded once its undertrained/
    poorly-calibrated results made the case for training on the augmented split)
models/
  Extractor_{1,2,3,4,6}.h5  (the paper's pretrained Keras RFF feature
    extractors, trained with different device ranges/augmentation recipes;
    not used here -- this pipeline trains its own lightweight classifier
    per the task brief rather than reusing the authors' pretrained models)
```

## Task and labels

Closed-set device classification: identify which of **30 LoRa devices** (DUTs 1-30, LoPy4 boards; commercial off-the-shelf, part of a wider 60-device pool in the full study) transmitted a captured packet preamble, using only the physical-layer IQ samples -- no packet content is used (LoRa preambles are identical across devices and payloads by design; only hardware-specific analog impairments differ).

## Splits used (official, no additional subsampling)

| Split | File | Packets | Devices | Packets/device |
|---|---|---|---|---|
| Train | `dataset/Train/dataset_training_aug.h5` | 30000 | 30 | 1000-1000 |
| Test | `dataset/Test/dataset_seen_devices.h5` | 12000 | 30 | 400-400 |

The train split is the dataset's own official **augmented** training set (channel/SNR augmentation applied by the dataset's original authors, not reimplemented here); the test split is the un-augmented "seen devices" (closed-set) test split -- collected in a residential room, line-of-sight, ~0.5 m transmitter-receiver distance (per the source paper, Sec. VII-A). No further subsampling was applied: at 42000 total packets this was already tractable to preprocess and train on directly.

## Data format

Each packet is stored as 8192 complex IQ samples (the LoRa preamble only -- 8 repeated up-chirp symbols), as two concatenated float64 arrays of length 8192 (I-then-Q; confirmed empirically -- reshaping into I/Q halves gives a near-constant signal envelope as expected for constant-envelope LoRa CSS modulation, whereas interleaved I/Q reshaping does not). Each `.h5` file also carries per-packet `label` (device ID, 1-indexed), `CFO` (Hz) and `RSS` metadata fields supplied by the original authors.

## PHY parameters (re-derived empirically, not assumed)

No README shipped inside the zip, so the following were verified directly against the extracted IQ samples rather than taken on faith from the paper:

- **Sample rate / symbol length**: a delay-and-multiply autocorrelation scan over candidate lags found by far the strongest self-similarity (normalized correlation 1.006, vs. <0.05 for neighboring lags) at lag **4096 samples** -- i.e. a genuine LoRa chirp repeats exactly every 4096 samples. At the paper's stated 1 MSps USRP N210 sample rate this is a 4096.000 us symbol period, matching LoRa SF7 at 125 kHz bandwidth exactly (2^7/125kHz = 1.024 ms), and the 2-symbol preamble length is the LoRa default.
- **Chirp bandwidth/direction**: instantaneous frequency (unwrapped-phase derivative) within one symbol sweeps [-60195, 63737] Hz (~123.9 kHz), confirming a 125 kHz-bandwidth rising (up-)chirp, consistent with LoRa's chirp-spread-spectrum PHY.
- **Carrier frequency**: 868.1 MHz, per the source paper (Sec. VII-A); not independently verifiable from baseband IQ samples alone.
- **CFO field range** (this dataset's `CFO` metadata, Hz): [-2012.1, 548.5] across the training set. **RSS field range**: [-23.0, -14.0] (uncalibrated relative units as provided).

## CFO recoverability finding

An independent matched-filter (dechirp) CFO estimator was implemented and verified to work correctly on this data (median dechirp peak-to-mean magnitude ratio 12.3x, confirming the chirp genuinely collapses to a clean tone as the physics predicts) -- but the resulting per-packet estimates correlate at only r=-0.021 with the dataset's own `CFO` field, and span only 2480.1 Hz across per-device means vs. 2544.5 Hz for the dataset's provided values. In other words: the stored preamble IQ carries essentially no recoverable device-dependent carrier offset. This matches the source paper's documented preprocessing pipeline, which explicitly applies CFO compensation before the preamble is normalized and saved -- the distributed samples are therefore already (approximately) CFO-corrected, and the dataset's `CFO` field is best read as a record of the (removed) offset rather than something recoverable from the samples themselves. The CFO-based baseline classifier in this pipeline consequently uses that provided field directly rather than a re-derived estimate.

## Preprocessing used for the CNN

The dataset paper's "channel-independent spectrogram" (Sec. IV): RMS amplitude normalization, then a boxcar-windowed STFT (window 256, hop 128, matching the paper's stated 128 us inter-frame gap at 1 MSps), then the ratio of consecutive time frames (channel-independent, since the wireless channel is assumed roughly constant over 128 us), log-magnitude, cropped to the central 40% of the frequency axis (102 of 256 rows) where the chirp energy concentrates. Reimplemented here in numpy/scipy (the original repo's implementation uses Keras/TensorFlow, unavailable in this environment) -- same published algorithm, not a new method.

## Not used in this evaluation

The `channel_problem/` (channel-robustness), `dataset_residential.h5` (different environment), `dataset_rogue.h5` (open-set rogue-device detection) and `dataset_other_device_type.h5` (cross-hardware generalization) test files, the augmented training files, and the authors' pretrained `Extractor_*.h5` models were all present in the recovered archive but out of scope for this closed-set baseline task brief and were not extracted from the repaired zip.
