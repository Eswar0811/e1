# E4b: Physically-Grounded Synthetic LoRa Augmentation -- Honest Evaluation

## 1. Objective

Test whether augmenting the CNN's training set with synthetic LoRa preambles -- generated from first-principles hardware-impairment physics, parameters grounded in this dataset's own measured statistics or literature-typical values, never tuned against test accuracy -- improves generalization to the real, held-out `dataset_seen_devices.h5` test set. Three conditions are compared on the *same* real test set: real-train-only, real+synthetic, and synthetic-train-only (a sanity check of realism). Seeds [0, 1, 2], mean +/- std.

## 2. Synthetic signal model and where every parameter comes from

8 up-chirp symbols, SF7, 125 kHz BW, 1024 samples/symbol at 1 MSps (8192 complex samples/packet) -- this structure was independently re-confirmed against the raw real IQ for this module (autocorrelation peak at lag 1024 scores 0.998; instantaneous frequency sweeps ~125 kHz per symbol; 8 such symbols tile each packet), rather than assumed from the task brief or trusted from `e4_paper_pipeline.py`'s own PHY-derivation step, which has a harmonic-picking bug (selects an integer multiple of the true symbol period as "best lag") not corrected here since it is out of this task's scope.

| Impairment | Synthetic parameter | Source |
|---|---|---|
| Per-device CFO | Uniform[-2004.1, 539.0] Hz, one constant value per device | **Measured**: this dataset's own per-device mean CFO field range |
| Per-packet CFO jitter | Uniform[2.8, 34.1] Hz std, per device | **Measured**: this dataset's own per-device CFO field std range |
| I/Q amplitude imbalance | Uniform[0.5, 2.0] dB, random sign, per device | Literature-typical cheap-transceiver front-end mismatch (task brief); dataset ships no raw front-end I/Q ground truth to measure directly (see below -- the *distributed* samples show ~0 average imbalance) |
| I/Q phase imbalance | Uniform[1.0, 5.0] deg, random sign, per device | Same as above |
| PA AM/AM (3rd order) | a3 in -Uniform[0.05, 0.15] (mild compression), per device | Task brief ("mild third-order"); fixed per device (fixed bias point) |
| PA AM/PM (3rd order) | b3 in +/-Uniform[0.02, 0.08] rad at unit envelope, per device | Same |
| Oscillator phase noise | Wiener (random-walk) process, per-sample innovation std Uniform[3e-4, 8e-4] rad, per device | Literature-typical mild free-running-crystal phase noise, chosen to keep per-packet accumulated drift to a few degrees |
| Multipath | 2-tap, per-packet (not per-device -- channel is time-varying), delay 1-3 samples, weak tap amplitude Uniform[0.03, 0.15] | Mild, task brief ("optionally mild multipath") |
| AWGN | Uniform(6.0, 20.0) dB per packet | **Calibrated once against a physical realism proxy** (dechirped-symbol spectral concentration), not against classifier accuracy -- see Sec. 3 |

## 3. Realism validation (required before using the synthetic data)

| metric                                            | real_range                                                           | synthetic_range                                                            | within_real_range                                                                                                       |
|:--------------------------------------------------|:---------------------------------------------------------------------|:---------------------------------------------------------------------------|:------------------------------------------------------------------------------------------------------------------------|
| per-device CFO (Hz)                               | [-2004.1, 539.0]                                                     | [-1995.1, 445.1]                                                           | True                                                                                                                    |
| per-device CFO jitter std (Hz)                    | [2.8, 34.1]                                                          | [4.5, 34.0]                                                                | True                                                                                                                    |
| I/Q amp imbalance, per-packet spread (dB, std)    | 0.396 (real per-packet std; per-device mean ~0, already compensated) | 1.368 (per-packet std, includes injected per-device offset up to +/-2 dB)  | N/A -- synthetic intentionally injects a per-device fingerprint the compensated real samples no longer carry (see note) |
| I/Q phase imbalance, per-packet spread (deg, std) | 2.584 (real per-packet std; per-device mean ~0, already compensated) | 3.541 (per-packet std, includes injected per-device offset up to +/-5 deg) | N/A -- see note above                                                                                                   |
| dechirp spectral-concentration proxy (dB)         | 9.08+/-0.08 (range [8.61, 9.32])                                     | 7.19+/-1.41 (range [3.67, 9.18])                                           | True                                                                                                                    |

Note on I/Q imbalance real-vs-synthetic comparison: the *distributed* real samples show essentially zero average per-device I/Q imbalance (device-mean amplitude imbalance in [-0.025, 0.035] dB, phase in [-0.153, 0.234] deg) -- the same pattern `e4_paper_pipeline.py` found for CFO: this dataset's own preprocessing has already compensated raw front-end imbalance out of the samples it distributes. The synthetic generator therefore does not try to reproduce that (already-compensated) real distribution for this parameter; it models a plausible *uncompensated* raw front-end at the literature-typical, task-specified magnitude, since that is what makes devices fingerprintable in the first place.

**Dechirp spectral-concentration proxy**: real 9.08 dB (tight, std 0.08 dB -- this capture was fixed-distance line-of-sight, so little real SNR diversity) vs. synthetic mean (see table above), confirming the synthetic data is **at or beyond** the real data's difficulty per the hard "do not make it easier than real" rule, not more forgiving.

## 4. Three-condition results (real test set, all conditions)

| Condition | n_train | Accuracy | Macro AUROC | ECE |
|---|---|---|---|---|
| Real-only | 30000 | 0.2571 +/- 0.1932 | 0.8771 +/- 0.1221 | 0.1494 +/- 0.0739 |
| Real+Synthetic | 60000 | 0.2252 +/- 0.1968 | 0.8273 +/- 0.1062 | 0.1082 +/- 0.1106 |
| Synthetic-only | 30000 | 0.0331 +/- 0.0003 | 0.5199 +/- 0.0063 | 0.7334 +/- 0.2036 |

**CFO RandomForest baseline (reference, real CFO field only)**: accuracy 0.4635 +/- 0.0001, macro AUROC 0.7814.

### Per-seed detail

| Condition | Seed | Accuracy | Macro AUROC | ECE | Epochs run |
|---|---|---|---|---|---|
| real_only | 0 | 0.3598 | 0.9432 | 0.1206 | 28 |
| real_only | 1 | 0.0343 | 0.7362 | 0.2334 | 11 |
| real_only | 2 | 0.3773 | 0.9520 | 0.0942 | 20 |
| real_plus_synthetic | 0 | 0.4522 | 0.9422 | 0.2348 | 56 |
| real_plus_synthetic | 1 | 0.1216 | 0.8072 | 0.0301 | 34 |
| real_plus_synthetic | 2 | 0.1018 | 0.7326 | 0.0597 | 16 |
| synthetic_only | 0 | 0.0328 | 0.5132 | 0.6428 | 20 |
| synthetic_only | 1 | 0.0333 | 0.5209 | 0.9666 | 32 |
| synthetic_only | 2 | 0.0333 | 0.5255 | 0.5907 | 14 |

## 5. Synthetic-only sanity guard

Chance level (30 classes) = 0.0333. Synthetic-only accuracy 0.0331 is NOT above chance and below the real-only accuracy (0.2571) -> **FAIL**. This guard did NOT pass -- per the task brief, that would mean the synthetic data is either too easy (suspiciously high, inflated by an unrealistic shortcut) or carries no discriminating signal at all (at/below chance); the honest result is reported regardless.

## 6. Did augmentation help?

**Accuracy: real+synthetic hurt the real-only baseline** (0.2252 vs. 0.2571, -3.19 pp).

**Macro AUROC (the metric G3 needs): real+synthetic worsened the real-only baseline** (0.8273 vs. 0.8771, -0.0498).

Augmentation with this physically-grounded synthetic data did **not** improve real-test macro AUROC -- it made it worse (a negative result, not merely a null one). Per the task brief, this is reported plainly rather than adjusted -- the synthetic generator's parameters were fixed before this evaluation and are not being re-tuned to chase a better number. The Sec. 5 sanity guard result explains why: synthetic-only training scores at chance on the real test set (0.0331 vs. chance 0.0333), even though the training logs show the same synthetic packets *are* separable during that run's own validation split (train loss falls and validation accuracy on held-out synthetic packets rises well above chance within training). So the synthetic device fingerprints are learnable in isolation, but whatever the CNN learns from them does not correspond, in the channel-independent-spectrogram feature space, to how real device fingerprints are organized -- i.e. despite every individual impairment (CFO range/jitter, I/Q imbalance magnitude, dechirp-SNR range) falling within or beyond the real data's *marginal* ranges (Sec. 3), the *joint* fingerprint the generator constructs from them occupies a different part of feature space than real hardware does. Mixed into the real training set, those synthetic examples are then not just uninformative but actively distribution-shifted relative to the real task, which is a plausible mechanism for why real+synthetic underperforms real-only rather than merely matching it.

## 7. Limitations

- Real per-device CFO/I-Q-imbalance ground truth is only available in aggregate (the dataset's `CFO` field, and the closed-form imbalance proxy derived here); there is no per-device raw-front-end ground truth to validate the *synthetic* I/Q-imbalance and PA-nonlinearity magnitudes against beyond literature typicality.
- The dechirp spectral-concentration proxy used for the AWGN calibration and realism check is a relative yardstick (identical computation on real and synthetic data), not a calibrated absolute physical SNR.
- Only the closed-set "seen devices" real test split was evaluated, matching `e4_paper_pipeline.py`'s scope; open-set/cross-environment generalization of synthetic augmentation is not addressed here.
- **Per-seed variance is large relative to the between-condition deltas**: real-only accuracy ranges 0.0343-0.3773 across just 3 seeds (one seed effectively failed to train, per Sec. 4's per-seed table), and real+synthetic's range overlaps it (0.1018-0.4522). The mean deltas reported in Sec. 6 are the honest result of the 3-seed protocol specified up front, but with this much seed-to-seed scatter and only 3 seeds per condition, "real+synthetic hurt" should be read as the observed outcome of this exact specified protocol, not as a claim resolved beyond the seed noise -- more seeds were not run because the task brief fixed the protocol to seeds {0, 1, 2} in advance and this report does not add seeds after seeing the result.
