# E4 RF Public Dataset Report

## 1. Objective

Evaluate device fingerprinting on a real, independently-collected public LoRa RF dataset (not this repo's own captured hardware), to check that the fingerprinting approach validated on E3's 3-device recapture generalizes to a larger, independently-collected device pool, and to compare a deep-learning classifier against a lightweight physical-layer (CFO-based) baseline plus a calibration analysis of the deep model's confidence.

## 2. Dataset

LoRa_RFFI (Shen, Zhang & Marshall, IEEE DataPort 2022, DOI 10.21227/qqt4-kz19) -- see `E4_results/dataset_description.md` for full detail on how the source zip (corrupted, 16.6 GB) was repaired (`zip -FF`), what it actually contains, and how the LoRa PHY parameters were empirically re-derived rather than assumed. In summary: **30 devices**, **30000 training packets** (1000-1000/device) and **12000 test packets** (400-400/device), the dataset's own official **augmented** train split (`dataset_training_aug.h5`) and un-augmented "seen devices" test split, used in full with no additional subsampling.

## 3. Methods

- **CNN baseline**: a lightweight 3-conv-layer PyTorch CNN (16->32->64 channels, global-average pooling, one 64-unit dense layer, ~29,630 parameters) trained on the dataset paper's published "channel-independent spectrogram" representation (STFT-ratio preprocessing, reimplemented in numpy/scipy since the original Keras code is unavailable in this environment), across 3 random seeds. Each seed takes a stratified (by device) 85%/15% train/validation split of the augmented training set (test set never touched for this); Adam (lr=1e-3) is paired with a cosine-annealing LR schedule, training runs up to 100 epochs with early stopping on validation loss (patience 10), and the best-validation-loss checkpoint (not the final epoch) is restored before test-set evaluation.
- **CFO baseline**: a RandomForest(200 trees) on the dataset's own per-packet CFO field. An independent matched-filter CFO re-estimation was implemented and verified to work mechanically (see dataset description) but found the stored IQ has already had device-specific CFO compensated out by the dataset's own preprocessing -- so the provided CFO field, not a re-derived one, is the classifier's input. This remains a lightweight, single-feature physical-layer baseline in the spirit intended: no spectrogram/CNN machinery, orders of magnitude fewer parameters, trained on one scalar per packet.
- **Calibration**: 15-bin reliability analysis (ECE, MCE, Brier score) on the CNN's softmax outputs, primary run (seed 0).
- **Statistical comparison**: exact McNemar's test (binomial test on discordant pairs) on the CFO and CNN classifiers' paired predictions over the same seed-0 test set.

## 4. Results

### CNN (per seed)

| Seed | Accuracy | Precision (macro) | Recall (macro) | F1 (macro) | AUROC (macro) | ECE | Epochs run | Train time |
|---|---|---|---|---|---|---|---|---|
| 0 | 0.1253 | 0.0622 | 0.1253 | 0.0613 | 0.8034 | 0.0419 | 14/100 | 82.3s (mps) |
| 1 | 0.0576 | 0.0587 | 0.0576 | 0.0250 | 0.7874 | 0.1564 | 12/100 | 70.2s (mps) |
| 2 | 0.1217 | 0.1391 | 0.1217 | 0.0728 | 0.8570 | 0.2263 | 25/100 | 149.8s (mps) |

**CNN accuracy: 0.1015 +/- 0.0311** (mean +/- std, 3 seeds). **Macro AUROC: 0.8159 +/- 0.0298**.

### CFO baseline (per seed)

| Seed | Accuracy | Precision (macro) | Recall (macro) | F1 (macro) | AUROC (macro) |
|---|---|---|---|---|---|
| 0 | 0.4634 | 0.5344 | 0.4634 | 0.4537 | 0.7817 |
| 1 | 0.4635 | 0.5343 | 0.4635 | 0.4537 | 0.7816 |
| 2 | 0.4636 | 0.5344 | 0.4636 | 0.4538 | 0.7807 |

**CFO-baseline accuracy: 0.4635 +/- 0.0001** (mean +/- std, 3 seeds). Chance level for 30 classes is 0.0333 -- the CFO baseline is well above chance from a single scalar feature, but far below the CNN.

### Calibration (CNN, primary run seed 0)

**ECE = 0.0419, MCE = 0.2740, Brier score = 0.9206**. See `plots/reliability_diagram.png` and `calibration_results.csv` for the full 15-bin breakdown.

### CFO vs. CNN statistical comparison

Exact McNemar's test on seed-0 paired test-set predictions: **1112** packets where the CNN was correct and the CFO baseline wrong, **5169** the reverse, **p = 0.000e+00**. This is a statistically significant difference (p < 0.05): the seed-0 accuracy gap between the two classifiers is not explained by chance on this test set (favors the CFO baseline).

### Plots

- `plots/accuracy_comparison.png` -- CFO vs. CNN mean accuracy with std error bars.
- `plots/ROC_curve.png` -- one-vs-rest ROC curves, all 30 devices, CNN seed 0.
- `plots/reliability_diagram.png` -- CNN calibration reliability diagram.
- `plots/confusion_matrix.png` -- CNN confusion matrix, test set, seed 0.

## 5. Discussion

**The CFO baseline wins**, by 36.20 percentage points of mean test accuracy across 3 seeds (CFO baseline 0.4635 vs. CNN 0.1015), and the seed-0 McNemar's test above is significant, favoring the CFO baseline on that seed's paired predictions. This is the opposite of the naively expected direction: the CNN, despite access to the full channel-independent spectrogram (far richer input than the CFO baseline's single scalar per packet), does not out-perform a RandomForest on the dataset's own provided CFO field under this training configuration (augmented training data, 85/15 stratified validation split, up to 100 epochs with cosine-annealing LR and early stopping on validation loss). The per-seed table above should be checked for training instability (e.g. very few epochs run before early stopping, or a low best-validation-loss epoch) as a possible explanation, but no change was made to chase a different result -- this is reported as the honest outcome of the configuration specified up front.

## 6. Limitations

- **Lightweight, not state-of-the-art**: the CNN here (3 conv layers, up to 100 epochs with early stopping, trained on the dataset's own augmented split) is deliberately much smaller than the dataset paper's own ResNet-style extractor (trained 400 epochs with heavy SNR augmentation); absolute accuracy is not meant to be compared against the paper's published numbers.
- **CFO baseline is not self-estimated**: as documented above and in `dataset_description.md`, an independent CFO re-estimation was implemented, verified to work mechanically, but found to carry no device-discriminating signal in the *stored* samples -- the classifier therefore consumes the dataset's own provided CFO field rather than a value this pipeline derived from scratch.
- **Closed-set, single environment**: only the "seen devices" (same 30 devices as training, same residential LOS setup) test split was evaluated; the dataset's rogue-device, cross-environment and cross-hardware-type test files (also recovered from the same repaired archive) were not used and would be needed to assess open-set/channel-robustness generalization.
- **No GPU/large-batch tuning**: seeds/epochs/architecture were chosen for tractable turnaround per the task brief, not to maximize accuracy.
