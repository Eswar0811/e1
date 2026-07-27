# Simulation Guide

How `puf_simulation.synthetic` and `puf_simulation.experiments.monte_carlo`
model a device and sweep it under noise -- the "is this synthetic model
believable, and are these sweeps statistically sound" reference. For the
exact formulas, see `docs/algorithms.md` section 1; this guide is about the
*design decisions* behind them.

## Why per-cell physics, not a flat error rate

A real SRAM PUF's reliability is famously non-uniform: most cells are
extremely stable across power cycles, a minority are borderline, and a
smaller minority are effectively coin flips. Modeling every cell with the
same flip probability would make enrollment's majority-voting and
reliability-classification logic trivial to get right and trivially wrong
for a real device. Instead, each cell gets a fixed intrinsic `bias` at
fabrication time and a `category` (stable/weak/unstable) that sets both its
nominal flip-probability range and how far its `bias` sits from the
metastable point -- so the *shape* of the reliability distribution
(`enrollment/README.md`'s example run: mostly `highly_reliable`, some
`unstable`, some `discarded`, very few in between) is a property of the
model, not hand-tuned per test.

## Environmental and aging effects

Temperature and voltage deviation from nominal both multiply flip
probability (symmetrically -- under- and over-volting are both modeled as
destabilizing, for simplicity); aging *reduces* flip probability
(saturating), matching the literature's observation that SRAM PUFs based on
NBTI-driven threshold-voltage drift tend to become more stable, not less,
over a device's lifetime -- never reaching zero instability. See
`synthetic/noise.py`'s `temperature_multiplier`/`voltage_multiplier`/
`aging_bias_bonus`.

`NoiseProfile` (also in `synthetic/noise.py`) is orthogonal to that
physical model: independent random-flip probability plus contiguous burst
errors, for testing scenarios the per-cell model alone can't produce (e.g.
a localized disturbance during one read, rather than a global stress
condition).

## Reproducibility as a first-class requirement

Every stream that needs randomness is deterministic given a seed, with
non-colliding namespacing across purposes -- see `docs/architecture.md`'s
"Reproducibility discipline" section for the concrete
`SeedSequence`/`spawn_key` mechanism and the regression test guarding it.
This is not just an engineering nicety: a Monte Carlo sweep whose trials
aren't independently reproducible would be useless for comparing two
configurations (did BER change because of the config, or because trial 47
happened to draw a different random secret this time?).

## Monte Carlo design: paired trials, not fresh devices per cell

`MonteCarloRunner` enrolls each simulated device (`device_seed = base_seed
+ trial_index`) **once**, then re-captures it under every configured noise
level -- not a fresh random device per `(noise_level, trial_index)` cell.
This is a paired design: it isolates the effect of noise from
device-to-device variation in reliable-bit count, so BER/FER-vs-noise
curves converge with fewer trials than an unpaired design would need. The
trade-off is that `trials_per_level` devices are shared *across* noise
levels rather than each level getting its own independent sample -- fine
for "how does reconstruction degrade with noise" questions, less
appropriate if you specifically need i.i.d. samples per level (in which
case, pass a disjoint `base_seed` per level to `run()` and merge the
DataFrames yourself).

## What to look for in `pufsim report`'s figures

- **Bit stability histogram / reliability histogram**: should be
  bimodal-ish (a large mass near `confidence=1.0`/`reliability_score=1.0`,
  a smaller tail toward 0) -- a flat or unimodal-at-0.5 distribution would
  indicate the cell-mix/flip-probability-range configuration in
  `synthetic.yaml` doesn't resemble real SRAM PUF literature.
- **Spatial reliability heatmap**: cells are independent in this model, so
  expect no spatial clustering -- if you add spatially-correlated noise
  (e.g. modeling a shared power rail), this is the figure that would reveal
  it.
- **BER/FER vs. noise**: both should be monotonically non-decreasing in
  noise level; a non-monotonic curve at a fixed `trials_per_level` usually
  means more trials are needed (check the accompanying 95% CI band) rather
  than a pipeline bug.
- **Key reproducibility vs. noise**: should exactly track
  `reconstruction_success` (checksum-verified reconstruction implies a
  deterministically-reproduced key) -- see
  `experiments/README.md`'s `key_reproducible` column and
  `tests/test_monte_carlo.py::test_success_implies_key_reproducible`.
