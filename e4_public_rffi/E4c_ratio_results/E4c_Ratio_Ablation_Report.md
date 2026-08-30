# E4c -- synthetic/real ratio training ablation

All accuracies and AUROCs below are measured on the **real**, held-out
`dataset_seen_devices.h5` (12,000 packets, 30 devices). Synthetic data is
training-only. The training pool size is held constant across every mix, so
only the ratio varies, never the sample count.

## Receiver-chain matched (fixed) (`compensated`)

| synth frac | accuracy | macro AUROC | ECE | diverged runs | mean epochs |
|---|---|---|---|---|---|
| 0.0 | 0.4594 ± 0.2059 | 0.9577 ± 0.0288 | 0.0840 | 0/3 | 79 |
| 0.3 | 0.3356 ± 0.0998 | 0.9134 ± 0.0168 | 0.1408 | 0/3 | 214 |
| 0.5 | 0.2321 ± 0.0618 | 0.8269 ± 0.0193 | 0.1160 | 0/3 | 218 |
| 0.7 | 0.0544 ± 0.0322 | 0.6901 ± 0.0456 | 0.0243 | 0/3 | 113 |
| 1.0 | 0.0325 ± 0.0022 | 0.5022 ± 0.0148 | 0.7069 | 0/3 | 81 |

**Realism gate:** Part A PASS; Part C span 60.4 Hz (PASS); Part B acc 0.0326 vs chance 0.0333, binomial p=0.683 (FAIL).

**CFO RandomForest reference:** accuracy 0.4619, macro AUROC 0.7905.

Divergent runs across the whole sweep: **0/15**.

## Guide verbatim (raw CFO on IQ) (`guide_verbatim`)

| synth frac | accuracy | macro AUROC | ECE | diverged runs | mean epochs |
|---|---|---|---|---|---|
| 0.0 | 0.4594 ± 0.2059 | 0.9577 ± 0.0288 | 0.0840 | 0/3 | 79 |
| 0.3 | 0.4551 ± 0.0947 | 0.9481 ± 0.0222 | 0.1545 | 0/3 | 159 |
| 0.5 | 0.1807 ± 0.1947 | 0.7936 ± 0.1070 | 0.0964 | 0/3 | 100 |
| 0.7 | 0.1645 ± 0.0451 | 0.7820 ± 0.0252 | 0.0767 | 0/3 | 218 |
| 1.0 | 0.0321 ± 0.0021 | 0.5093 ± 0.0054 | 0.8893 | 0/3 | 75 |

**Realism gate:** Part A PASS; Part C span 2059.3 Hz (FAIL); Part B acc 0.0325 vs chance 0.0333, binomial p=0.701 (FAIL).

**CFO RandomForest reference:** accuracy 0.4619, macro AUROC 0.7905.

Divergent runs across the whole sweep: **0/15**.

## Plots

![accuracy_vs_ratio](plots/accuracy_vs_ratio.png)
![auroc_vs_ratio](plots/auroc_vs_ratio.png)
![ece_vs_ratio](plots/ece_vs_ratio.png)
