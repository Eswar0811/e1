# Correction to the E4 record: early-stopping truncation

**Date:** 2026-08-30. **Scope:** every E4/E4b CNN accuracy produced with
`patience=10`, which is all of them prior to this note.

## The defect

The E4 lightweight CNN uses early stopping on validation loss with
`patience=10` and `CosineAnnealingLR(T_max=100)`. The validation curve on this
task is spiky, so `patience=10` fires at an essentially arbitrary point on the
descent and freezes whatever checkpoint happened to be best so far. Training is
truncated long before convergence, and *where* each seed gets truncated is
close to random.

Measured on 60-epoch curves with early stopping **disabled** (N=15000
stratified real packets, grad clip 5.0, Adam lr=1e-3):

| seed | patience=10 fires | true best epoch | val loss taken -> true | val acc at true best |
|------|-------------------|-----------------|------------------------|----------------------|
| 0    | epoch 15          | epoch 46        | 2.827 -> 1.529         | 0.458                |
| 1    | epoch 33          | epoch 23        | 1.799 -> 1.799         | 0.379                |
| 2    | epoch 12          | epoch 23        | 3.200 -> 1.725         | 0.401                |

Allowed to train, every seed converges to val loss 1.5-1.8 and val accuracy
0.38-0.46. The wild seed-to-seed spread is truncation, not model instability.

## Consequence 1 -- E4b's headline numbers are artifacts

`E4b_summary.json` reports `real_only` accuracy **0.257 +/- 0.193** and an
augmentation effect of **-3.19 pp**, and its per-seed table records seed 1 at
0.0343 (chance). That seed did **not** "fail to train" -- it was truncated,
exactly like the others, just earlier. The +/-0.193 is the truncation lottery.
A difference of means between two sets of truncated runs measures nothing, so
the -3.19 pp "synthetic augmentation hurts" effect is **withdrawn**. E4b's
`synthetic_sanity_guard` failure (synthetic-only at chance) is unaffected --
that result is robust and was independently reconfirmed in E4c.

## Consequence 2 -- the E4 main result is affected too (IMPORTANT)

This is the more consequential one, because the E4 main result is a paper
claim. Commit `e9739f9` ("Retrain E4 CNN properly and report honest result
(CFO baseline wins)") reports:

| source | CNN accuracy | config | CFO baseline |
|--------|--------------|--------|--------------|
| committed `e9739f9` E4_summary.json | **0.1015 +/- 0.0311** (3 seeds) | patience=10, 100 ep, 30k packets | 0.4635 |
| working-tree 20-seed rerun (uncommitted) | **0.2092 +/- 0.1240** (20 seeds) | patience=10, 100 ep, 30k packets | 0.4636 |
| **E4c f=0.0, converged** | **0.4594** (3 seeds: 0.6192/0.5319/0.2271) | patience=40, 250 ep, **15k packets** | 0.4619 |

The converged CNN reaches **0.459 on half the training data**, against 0.102
truncated on all of it. Its f=0.0 runs stopped at 107/76/55 epochs with best
val loss 1.14/1.32/2.12 -- well short of the 250 cap, i.e. genuinely converged.

The 20-seed rerun's std of **0.124** is the truncation signature: more seeds
did not stabilize the mean, because the variance is not sampling noise, it is
truncation.

**Therefore the claim "the CFO baseline beats the CNN" (0.4635 vs 0.1015, a
36-point gap) is not established.** At convergence the CNN reaches
approximately the CFO baseline's accuracy using half the data. The direction
of the comparison may well reverse, and the McNemar test in
`cfo_vs_cnn_statistical_test` (p=0.0) was computed on a truncated CNN's
predictions, so its p-value does not support the published claim either.

This note does **not** assert that the CNN beats the CFO baseline. It asserts
that the published comparison rests on a truncated CNN and is therefore
unsupported. Settling it would require rerunning E4's own configuration
(30k packets, all seeds) with `patience>=40` and `T_max` tracking `_N_EPOCHS`.
That run has NOT been performed.

## What is unaffected

- The CFO baseline itself (RandomForest on the dataset-provided CFO field,
  0.4635 +/- 7e-05). No early stopping involved.
- The CFO-recoverability finding: stored IQ carries no recoverable
  device-dependent carrier offset (r=-0.021, per-device span 65 Hz vs 2544 Hz
  for the metadata field). Independently reconfirmed in E4c.
- E4c's own conclusions, which were produced at `patience=40`/250 epochs:
  synthetic-only training transfers at chance (binomial p=0.507 over 12,000
  real test packets), and physical realism is decoupled from transfer
  (Part C moved 34x, Part B not at all).

## Fix, for any future E4 run

Use `patience >= 40` with `_N_EPOCHS >= 250` and assert
`CosineAnnealingLR.T_max == _N_EPOCHS`. Use the deterministic per-device
train/val split in `e4_ratio_ablation.stratified_train_val_split` rather than
`train_test_split(..., stratify=y)`, whose output depends on row order. Set
`OMP_NUM_THREADS=1` before importing torch or the training loop segfaults
(two libomp copies: torch vs the scipy/sklearn stack).

---

# RESOLVED (2026-08-30): the convergence rerun

E4's own configuration was rerun with the single change `patience=10 -> 40`
(and `_N_EPOCHS 100 -> 250`, required for patience=40 to be reachable;
`T_max` asserted to track it). No gradient clipping was added -- this is E4's
own model, simply not truncated. Same 30k train split, same 12k real test
split, same 20 seeds, same everything else. Pre-registered in
`E4_results/PRECOMMITMENT_convergence_rerun.md`.

## Convergence verified

2/20 runs hit the 250-epoch cap; epochs used ranged 48-250 (median 79).
**0/20 diverged** (all best val loss < ln 30 = 3.401). **0/20 seeds landed at
chance** -- the truncation lottery that produced chance-level seeds is gone.

## The published comparison reversed

| metric | CNN (converged, 20 seeds) | CFO baseline | verdict |
|--------|---------------------------|--------------|---------|
| accuracy | **0.5237 +/- 0.2018** | 0.4636 +/- 0.0001 | diff +0.060, **p=0.198 -- NOT significant** |
| macro AUROC | **0.9652 +/- 0.0268** | 0.7813 +/- 0.0010 | diff +0.184, **p=8.7e-18 -- decisive** |

Previously published: CNN 0.1015 +/- 0.0311 (3 seeds) and 0.2092 +/- 0.1240
(20 seeds), both truncated. The converged CNN is **5.2x** the originally
published accuracy.

**On accuracy the two are statistically indistinguishable** (paired t p=0.198,
Wilcoxon p=0.202; 13/20 seeds beat the baseline). The CNN mean is higher but
its seed variance is large (std 0.202, range 0.173-0.906), so "the CNN beats
the CFO baseline on accuracy" is NOT supported.

**On AUROC the CNN is decisively better** -- 20/20 seeds, and the *worst* CNN
seed (0.9056) exceeds the *best* CFO seed (0.7825). This is robust to the
seed variance that defeats the accuracy comparison.

The two metrics differ because AUROC measures ranking quality while accuracy
depends on the argmax decision. The CNN ranks devices well and consistently;
its top-1 decisions are seed-unstable (ECE 0.05-0.18).

McNemar on seed 0's per-packet predictions now favours the CNN
(n10=3031 CNN-correct/CFO-wrong vs n01=2415, p=7.3e-17), reversing the
previously published p=0.0 in the CFO baseline's favour. Note this is a
single seed; the across-seed accuracy test above is the more conservative
reading and is the one that should be quoted.

## Bottom line for Section VII-B

The claim "the CFO baseline beats the CNN" is **refuted**. The replacement
claim is *not* "the CNN wins on accuracy" -- that is unsupported (p=0.198).
The supportable statement is: the converged CNN extracts substantially more
device-discriminative information than the CFO baseline (AUROC 0.965 vs
0.781, 20/20 seeds, p<1e-17), while its top-1 accuracy is high-variance
across seeds (0.524 +/- 0.202) and not significantly different from the
baseline's 0.464. The CFO baseline remains far cheaper and essentially
zero-variance.
