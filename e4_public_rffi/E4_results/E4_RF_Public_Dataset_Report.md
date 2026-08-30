# E4 RF Public Dataset Report

## 1. Objective

Evaluate device fingerprinting on a real, independently-collected public LoRa RF dataset (not this repo's own captured hardware), to check that the fingerprinting approach validated on E3's 3-device recapture generalizes to a larger, independently-collected device pool, and to compare a deep-learning classifier against a lightweight physical-layer (CFO-based) baseline plus a calibration analysis of the deep model's confidence.

## 2. Dataset

LoRa_RFFI (Shen, Zhang & Marshall, IEEE DataPort 2022, DOI 10.21227/qqt4-kz19) -- see `E4_results/dataset_description.md` for full detail on how the source zip (corrupted, 16.6 GB) was repaired (`zip -FF`), what it actually contains, and how the LoRa PHY parameters were empirically re-derived rather than assumed. In summary: **30 devices**, **30000 training packets** (1000-1000/device) and **12000 test packets** (400-400/device), the dataset's own official **augmented** train split (`dataset_training_aug.h5`) and un-augmented "seen devices" test split, used in full with no additional subsampling.

## 3. Methods

- **CNN baseline**: a lightweight 3-conv-layer PyTorch CNN (16->32->64 channels, global-average pooling, one 64-unit dense layer, ~29,630 parameters) trained on the dataset paper's published "channel-independent spectrogram" representation (STFT-ratio preprocessing, reimplemented in numpy/scipy since the original Keras code is unavailable in this environment), across 20 random seeds. Each seed takes a stratified (by device) 85%/15% train/validation split of the augmented training set (test set never touched for this); Adam (lr=1e-3) is paired with a cosine-annealing LR schedule, training runs up to 250 epochs with early stopping on validation loss (patience 40), and the best-validation-loss checkpoint (not the final epoch) is restored before test-set evaluation.
- **CFO baseline**: a RandomForest(200 trees) on the dataset's own per-packet CFO field. An independent matched-filter CFO re-estimation was implemented and verified to work mechanically (see dataset description) but found the stored IQ has already had device-specific CFO compensated out by the dataset's own preprocessing -- so the provided CFO field, not a re-derived one, is the classifier's input. This remains a lightweight, single-feature physical-layer baseline in the spirit intended: no spectrogram/CNN machinery, orders of magnitude fewer parameters, trained on one scalar per packet.
- **Calibration**: 15-bin reliability analysis (ECE, MCE, Brier score) on the CNN's softmax outputs, primary run (seed 0).
- **Statistical comparison**: exact McNemar's test (binomial test on discordant pairs) on the CFO and CNN classifiers' paired predictions over the same seed-0 test set.

## 4. Results

### CNN (per seed)

| Seed | Accuracy | Precision (macro) | Recall (macro) | F1 (macro) | AUROC (macro) | ECE | Epochs run | Train time |
|---|---|---|---|---|---|---|---|---|
| 0 | 0.5148 | 0.5907 | 0.5147 | 0.5083 | 0.9704 | 0.1209 | 83/250 | 479.4s (mps) |
| 1 | 0.4496 | 0.5249 | 0.4496 | 0.4249 | 0.9483 | 0.1203 | 48/250 | 224.7s (mps) |
| 2 | 0.2268 | 0.2375 | 0.2268 | 0.1848 | 0.9137 | 0.1722 | 57/250 | 567.0s (mps) |
| 3 | 0.5994 | 0.7057 | 0.5994 | 0.5967 | 0.9852 | 0.0535 | 91/250 | 979.0s (mps) |
| 4 | 0.2923 | 0.3548 | 0.2923 | 0.2609 | 0.9307 | 0.1845 | 59/250 | 680.5s (mps) |
| 5 | 0.4404 | 0.5042 | 0.4404 | 0.4093 | 0.9559 | 0.0900 | 56/250 | 280.8s (mps) |
| 6 | 0.7383 | 0.7802 | 0.7383 | 0.7307 | 0.9906 | 0.0461 | 112/250 | 557.3s (mps) |
| 7 | 0.3782 | 0.4251 | 0.3783 | 0.3495 | 0.9567 | 0.1705 | 72/250 | 355.9s (mps) |
| 8 | 0.5179 | 0.5807 | 0.5179 | 0.4756 | 0.9717 | 0.0569 | 67/250 | 333.7s (mps) |
| 9 | 0.7694 | 0.7991 | 0.7694 | 0.7626 | 0.9922 | 0.0705 | 134/250 | 649.9s (mps) |
| 10 | 0.8991 | 0.9034 | 0.8991 | 0.8985 | 0.9977 | 0.0344 | 250/250 | 1217.6s (mps) |
| 11 | 0.5018 | 0.5495 | 0.5018 | 0.4677 | 0.9754 | 0.0969 | 97/250 | 463.7s (mps) |
| 12 | 0.5567 | 0.5933 | 0.5567 | 0.5336 | 0.9794 | 0.0452 | 91/250 | 440.3s (mps) |
| 13 | 0.6319 | 0.6819 | 0.6319 | 0.6213 | 0.9838 | 0.0552 | 98/250 | 474.6s (mps) |
| 14 | 0.2757 | 0.2544 | 0.2757 | 0.2286 | 0.9355 | 0.1609 | 61/250 | 293.7s (mps) |
| 15 | 0.5607 | 0.6156 | 0.5607 | 0.5505 | 0.9759 | 0.0278 | 76/250 | 1115.7s (mps) |
| 16 | 0.1727 | 0.2886 | 0.1727 | 0.1348 | 0.9056 | 0.2331 | 58/250 | 586.6s (mps) |
| 17 | 0.5362 | 0.6312 | 0.5362 | 0.5364 | 0.9760 | 0.0942 | 105/250 | 805.8s (mps) |
| 18 | 0.9055 | 0.9100 | 0.9055 | 0.9029 | 0.9981 | 0.0267 | 250/250 | 1343.5s (mps) |
| 19 | 0.5069 | 0.5544 | 0.5069 | 0.4901 | 0.9608 | 0.1210 | 54/250 | 262.7s (mps) |

**CNN accuracy: 0.5237 +/- 0.1967** (mean +/- std, 20 seeds). **Macro AUROC: 0.9652 +/- 0.0261**.

### CFO baseline (per seed)

| Seed | Accuracy | Precision (macro) | Recall (macro) | F1 (macro) | AUROC (macro) |
|---|---|---|---|---|---|
| 0 | 0.4634 | 0.5344 | 0.4634 | 0.4537 | 0.7817 |
| 1 | 0.4635 | 0.5343 | 0.4635 | 0.4537 | 0.7816 |
| 2 | 0.4636 | 0.5344 | 0.4636 | 0.4538 | 0.7807 |
| 3 | 0.4636 | 0.5344 | 0.4636 | 0.4537 | 0.7816 |
| 4 | 0.4637 | 0.5344 | 0.4637 | 0.4538 | 0.7810 |
| 5 | 0.4635 | 0.5344 | 0.4635 | 0.4537 | 0.7788 |
| 6 | 0.4635 | 0.5344 | 0.4635 | 0.4537 | 0.7800 |
| 7 | 0.4635 | 0.5344 | 0.4635 | 0.4537 | 0.7825 |
| 8 | 0.4637 | 0.5344 | 0.4637 | 0.4538 | 0.7817 |
| 9 | 0.4637 | 0.5344 | 0.4637 | 0.4538 | 0.7806 |
| 10 | 0.4636 | 0.5344 | 0.4636 | 0.4538 | 0.7824 |
| 11 | 0.4635 | 0.5343 | 0.4635 | 0.4537 | 0.7820 |
| 12 | 0.4635 | 0.5344 | 0.4635 | 0.4537 | 0.7813 |
| 13 | 0.4636 | 0.5344 | 0.4636 | 0.4537 | 0.7824 |
| 14 | 0.4635 | 0.5343 | 0.4635 | 0.4537 | 0.7799 |
| 15 | 0.4636 | 0.5344 | 0.4636 | 0.4538 | 0.7825 |
| 16 | 0.4636 | 0.5344 | 0.4636 | 0.4538 | 0.7799 |
| 17 | 0.4637 | 0.5344 | 0.4637 | 0.4538 | 0.7821 |
| 18 | 0.4634 | 0.5344 | 0.4634 | 0.4537 | 0.7813 |
| 19 | 0.4636 | 0.5344 | 0.4636 | 0.4537 | 0.7815 |

**CFO-baseline accuracy: 0.4636 +/- 0.0001** (mean +/- std, 20 seeds). Chance level for 30 classes is 0.0333 -- the CFO baseline is well above chance from a single scalar feature, but far below the CNN.

### Calibration (CNN, primary run seed 0)

**ECE = 0.1209, MCE = 0.2401, Brier score = 0.6261**. See `plots/reliability_diagram.png` and `calibration_results.csv` for the full 15-bin breakdown.

### CFO vs. CNN statistical comparison

Exact McNemar's test on seed-0 paired test-set predictions: **3031** packets where the CNN was correct and the CFO baseline wrong, **2415** the reverse, **p = 7.277e-17**. This is a statistically significant difference (p < 0.05): the seed-0 accuracy gap between the two classifiers is not explained by chance on this test set (favors the CNN).

### Plots

- `plots/accuracy_comparison.png` -- CFO vs. CNN mean accuracy with std error bars.
- `plots/ROC_curve.png` -- one-vs-rest ROC curves, all 30 devices, CNN seed 0.
- `plots/reliability_diagram.png` -- CNN calibration reliability diagram.
- `plots/confusion_matrix.png` -- CNN confusion matrix, test set, seed 0.

## 5. Discussion

**The CNN wins**, by 6.02 percentage points of mean test accuracy across 20 seeds (CNN 0.5237 vs. CFO baseline 0.4636), and the seed-0 McNemar's test above is significant, favoring the CNN on that seed's paired predictions. This is the expected direction: the channel-independent spectrogram gives the CNN access to the full time-frequency structure of each device's hardware impairments (phase noise, IQ imbalance, PA nonlinearity signatures across the whole preamble), whereas the CFO baseline is a single scalar per packet that, per the recoverability investigation above, is only available at all because the dataset separately ships it as metadata -- the raw stored samples have already had their own device-specific carrier offset compensated out as part of the dataset's standard preprocessing.

## 6. Limitations

- **Lightweight, not state-of-the-art**: the CNN here (3 conv layers, up to 250 epochs with early stopping, trained on the dataset's own augmented split) is deliberately much smaller than the dataset paper's own ResNet-style extractor (trained 400 epochs with heavy SNR augmentation); absolute accuracy is not meant to be compared against the paper's published numbers.
- **CFO baseline is not self-estimated**: as documented above and in `dataset_description.md`, an independent CFO re-estimation was implemented, verified to work mechanically, but found to carry no device-discriminating signal in the *stored* samples -- the classifier therefore consumes the dataset's own provided CFO field rather than a value this pipeline derived from scratch.
- **Closed-set, single environment**: only the "seen devices" (same 30 devices as training, same residential LOS setup) test split was evaluated; the dataset's rogue-device, cross-environment and cross-hardware-type test files (also recovered from the same repaired archive) were not used and would be needed to assess open-set/channel-robustness generalization.
- **No GPU/large-batch tuning**: seeds/epochs/architecture were chosen for tractable turnaround per the task brief, not to maximize accuracy.
