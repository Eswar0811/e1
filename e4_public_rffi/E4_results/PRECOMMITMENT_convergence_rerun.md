# E4 main-result convergence rerun -- pre-commitment

Written BEFORE the rerun was launched and before any of its numbers were seen.

## Why this run exists

Commit `e9739f9` reports the E4 headline as CNN **0.1015 +/- 0.0311** against a
CFO baseline of **0.4635**, and the working-tree 20-seed rerun reports CNN
**0.2092 +/- 0.1240**. Both were produced with `patience=10`, which
`NOTE_early_stopping_correction.md` shows truncates training at an essentially
arbitrary point on a spiky validation curve. The converged E4c f=0.0 CNN
reaches **0.4594 on half the training data**. The published comparison is
therefore unsupported -- in either direction.

This run re-measures E4's own configuration without the truncation defect.

## The single change

    _EARLY_STOP_PATIENCE:  10 -> 40
    _N_EPOCHS:            100 -> 250   (required for patience=40 to be reachable)
    CosineAnnealingLR(T_max=_N_EPOCHS) -- tracks automatically, asserted

Everything else is E4's existing configuration, untouched: same 30,000-packet
official augmented train split, same 12,000-packet real test split, same
3-conv LightCNN, same Adam lr=1e-3, same cosine schedule, same batch size 64,
same 85/15 stratified split, same 20 seeds, same channel-independent
spectrogram front end.

**No gradient clipping is added**, even though E4c used it. Adding it would be
a second change and would stop this from being E4's own model. If seeds
diverge (best val loss >= ln 30 = 3.401), that is reported as a divergence
count, not fixed.

## Decision rule, fixed in advance

- Whatever this run reports becomes Section VII-B. If the CNN beats the CFO
  baseline, that is the result. If the CFO baseline still wins, that is the
  result. If they are statistically indistinguishable, that is the result.
- The McNemar CNN-vs-CFO test is recomputed on the converged predictions and
  its exact p-value reported, whatever it is. A p > 0.05 is never written up
  as an effect.
- Convergence is verified before interpretation: cap-hit count at 250 epochs,
  divergence count, and per-seed spread. If many runs hit the cap, absolute
  values are reported as lower bounds.
- **This is the last configuration change to E4.** No further architectures,
  datasets, configs, or seeds afterwards, whatever the outcome. If the result
  is ambiguous, "ambiguous" is the finding and it ships that way.

## Not in scope

The E4c ratio ablation is finished and committed at `cfd9aa7` on branch
`e4c-ratio-ablation`. This run does not revisit it. Its conclusions
(synthetic-only transfers at chance; realism decoupled from transfer) were
produced at patience=40 and are unaffected.
