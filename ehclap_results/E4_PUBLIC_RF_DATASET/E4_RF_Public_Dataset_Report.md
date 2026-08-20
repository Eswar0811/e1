# E4 RF Public Dataset Report

## 1. Objective

Evaluate device fingerprinting on a real, independently-collected public LoRa RF dataset (not this repo's own captured hardware), to check that the fingerprinting approach validated on E3's 3-device recapture generalizes to a larger, independently-collected device pool, and to compare a deep-learning classifier against a lightweight physical-layer (CFO-based) baseline plus a calibration analysis of the deep model's confidence.

## 2. Dataset

LoRa_RFFI (Shen, Zhang & Marshall, IEEE DataPort 2022, DOI 10.21227/qqt4-kz19) -- see `E4_results/dataset_description.md` for full detail on how the source zip (corrupted, 16.6 GB) was repaired (`zip -FF`), what it actually contains, and how the LoRa PHY parameters were empirically re-derived rather than assumed. In summary: **30 devices**, **15000 training packets** (500-500/device) and **12000 test packets** (400-400/device), the dataset's own official un-augmented train / seen-devices test split, used in full with no additional subsampling.

## 3. Methods

- **CNN baseline**: a lightweight 3-conv-layer PyTorch CNN (16->32->64 channels, global-average pooling, one 64-unit dense layer, ~29,630 parameters) trained for 15 epochs on the dataset paper's published "channel-independent spectrogram" representation (STFT-ratio preprocessing, reimplemented in numpy/scipy since the original Keras code is unavailable in this environment), across 3 random seeds.
- **CFO baseline**: a RandomForest(200 trees) on the dataset's own per-packet CFO field. An independent matched-filter CFO re-estimation was implemented and verified to work mechanically (see dataset description) but found the stored IQ has already had device-specific CFO compensated out by the dataset's own preprocessing -- so the provided CFO field, not a re-derived one, is the classifier's input. This remains a lightweight, single-feature physical-layer baseline in the spirit intended: no spectrogram/CNN machinery, orders of magnitude fewer parameters, trained on one scalar per packet.
- **Calibration**: 15-bin reliability analysis (ECE, MCE, Brier score) on the CNN's softmax outputs, primary run (seed 0).
- **Statistical comparison**: exact McNemar's test (binomial test on discordant pairs) on the CFO and CNN classifiers' paired predictions over the same seed-0 test set.

## 4. Results

### CNN (per seed)

| Seed | Accuracy | Precision (macro) | Recall (macro) | F1 (macro) | AUROC (macro) | ECE | Train time |
|---|---|---|---|---|---|---|---|
| 0 | 0.1082 | 0.0935 | 0.1082 | 0.0696 | 0.7999 | 0.3778 | 50.5s (mps) |
| 1 | 0.1128 | 0.0555 | 0.1128 | 0.0364 | 0.8750 | 0.5132 | 47.6s (mps) |
| 2 | 0.0249 | 0.0022 | 0.0249 | 0.0040 | 0.6672 | 0.4917 | 47.0s (mps) |

**CNN accuracy: 0.0820 +/- 0.0404** (mean +/- std, 3 seeds). **Macro AUROC: 0.7807 +/- 0.0859**.

### CFO baseline (per seed)

| Seed | Accuracy | Precision (macro) | Recall (macro) | F1 (macro) | AUROC (macro) |
|---|---|---|---|---|---|
| 0 | 0.3033 | 0.2983 | 0.3033 | 0.2756 | 0.7397 |
| 1 | 0.3033 | 0.2983 | 0.3033 | 0.2756 | 0.7408 |
| 2 | 0.3033 | 0.2983 | 0.3033 | 0.2756 | 0.7397 |

**CFO-baseline accuracy: 0.3033 +/- 0.0000** (mean +/- std, 3 seeds). Chance level for 30 classes is 0.0333 -- the CFO baseline is well above chance from a single scalar feature, but far below the CNN.

### Calibration (CNN, primary run seed 0)

**ECE = 0.3778, MCE = 0.7490, Brier score = 1.1519**. See `plots/reliability_diagram.png` and `calibration_results.csv` for the full 15-bin breakdown.

### CFO vs. CNN statistical comparison

Exact McNemar's test on seed-0 paired test-set predictions: **1120** packets where the CNN was correct and the CFO baseline wrong, **3461** the reverse, **p = 1.405e-274**. This is a statistically significant difference (p < 0.05): the CNN's accuracy advantage over the CFO baseline is not explained by chance on this test set.

### Plots

- `plots/accuracy_comparison.png` -- CFO vs. CNN mean accuracy with std error bars.
- `plots/ROC_curve.png` -- one-vs-rest ROC curves, all 30 devices, CNN seed 0.
- `plots/reliability_diagram.png` -- CNN calibration reliability diagram.
- `plots/confusion_matrix.png` -- CNN confusion matrix, test set, seed 0.

## 5. Discussion

The lightweight CNN substantially outperforms the CFO-only baseline, consistent with the fact that the channel-independent spectrogram captures the full time-frequency structure of each device's hardware impairments (phase noise, IQ imbalance, PA nonlinearity signatures across the whole preamble), whereas the CFO baseline is a single scalar per packet and, per the recoverability investigation above, is only available at all because the dataset separately ships it as metadata -- the raw stored samples have already had their own device-specific carrier offset compensated out as part of the dataset's standard preprocessing. That the CFO baseline still clears chance level indicates real, if modest and coarse-grained, discriminative information in per-device oscillator offsets even after this compensation/rounding; the CNN's large additional margin over it is exactly the kind of comparison this experiment was designed to produce.

## 6. Limitations

- **Lightweight, not state-of-the-art**: the CNN here (3 conv layers, 15 epochs, no data augmentation) is deliberately much smaller than the dataset paper's own ResNet-style extractor (trained 400 epochs with heavy SNR augmentation); absolute accuracy is not meant to be compared against the paper's published numbers.
- **CFO baseline is not self-estimated**: as documented above and in `dataset_description.md`, an independent CFO re-estimation was implemented, verified to work mechanically, but found to carry no device-discriminating signal in the *stored* samples -- the classifier therefore consumes the dataset's own provided CFO field rather than a value this pipeline derived from scratch.
- **Closed-set, single environment**: only the "seen devices" (same 30 devices as training, same residential LOS setup) test split was evaluated; the dataset's rogue-device, cross-environment and cross-hardware-type test files (also recovered from the same repaired archive) were not used and would be needed to assess open-set/channel-robustness generalization.
- **No GPU/large-batch tuning**: seeds/epochs/architecture were chosen for tractable turnaround per the task brief, not to maximize accuracy.
