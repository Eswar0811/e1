# E4c final run -- pre-commitment

Written BEFORE the converged run was launched, and before any of its numbers
were seen. Recorded here so the stopping point is external rather than a
judgement made mid-analysis.

## Purpose of this run

The final run exists **only** to resolve `f=0.0` vs `f=0.3` after convergence.
The preceding run could not decide it: `f=0.0` carried a seed truncated at
chance (0.0333, stopped at epoch 26), giving +/-0.238, and 9/15 (compensated)
and 7/15 (verbatim) runs hit the 100-epoch cap while still improving.

## What is already settled and does NOT depend on this run

1. **`f=1.0` collapses to chance.** Established by binomial test over the
   12,000 real test packets (acc 0.0333, p=0.507, macro AUROC 0.500/0.493),
   which does not depend on seed-to-seed variance. Synthetic-only transfer is
   zero.
2. **The regularizer finding.** The physically-corrected generator is *worse*
   than the uncorrected one at f=0.3 (0.303 vs 0.436; same sign on all three
   seeds), while Part C shows the correction moved physical realism 34x
   (2059 Hz -> 60 Hz vs real 48.8-65.1 Hz) and Part B shows it moved
   sim-to-real transfer not at all (0.0333 -> 0.0333). The synthetic data acts
   as a regularizer, not a carrier of device fingerprints; realism is
   irrelevant to that role.

These are the headline results. This run cannot overturn them and is not
being run to re-examine them.

## Decision rule, fixed in advance

- If `f=0.3` vs `f=0.0` is **not** significant after convergence, it is
  reported as **"no significant difference at the low-synthetic end"**.
  Not as a curve. Not as evidence of a regularization benefit. Not as a trend.
- Exact p-values are reported whatever they are. A p > 0.05 is never
  reported as an effect.
- **No fourth configuration change after this run.** This is the last one.
  If the result is still ambiguous, "ambiguous at n=3" is the finding.

## Configuration (identical for every f, every seed, both variants)

    _EARLY_STOP_PATIENCE = 40     # was 10 -> 25; diagnosed truncation fix
    _N_EPOCHS            = 250    # was 100; runs still improving at the cap
    _GRAD_CLIP_NORM      = 5.0    # unchanged; 0 divergence, selected on val loss
    CosineAnnealingLR(T_max=_N_EPOCHS)   # must track 250, verified explicitly
    deterministic per-seed stratified train/val split, all 30 devices in val

Test set remains behind the LockedTestSet runtime guard; touched once per
(mix, seed) at eval only.
