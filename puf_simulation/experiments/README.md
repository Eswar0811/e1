# puf_simulation/experiments (Phase D8/D9)

`monte_carlo.py` -- `MonteCarloRunner(synthetic_config, enrollment_config,
reconstruction_config, crypto_config).run(noise_levels=..., trials_per_level=...,
base_seed=...)` runs the full enroll -> helper-data -> noisy-recapture ->
reconstruct -> derive-key pipeline many times and returns a tidy
`pandas.DataFrame`, one row per trial:

| column | meaning |
|---|---|
| `noise_level`, `trial_index`, `device_seed` | which trial |
| `reliable_bit_count` | enrollment output size |
| `enrollment_ok` | enough reliable bits for the configured ECC? |
| `reconstruction_success` | checksum matched after ECC decode |
| `key_reproducible` | derived key matches the one from enrollment |
| `errors_corrected` | bit errors the ECC decode corrected |
| `ber` | bit error rate at the codeword positions, pre-ECC |

**Design**: each trial's device (`device_seed = base_seed + trial_index`) is
enrolled *once* and then re-captured under noise at every configured level
-- a paired design that reduces variance versus a fresh device per
`(level, trial)` cell, and reuses the same RNG-independence discipline as
`synthetic.generator` (see `_HELPER_SECRET_SPAWN_KEY`) so the helper-secret
draw can never coincide with one of the device's own boot streams. Fully
reproducible: the same `base_seed` always produces the same DataFrame.

## Example

```python
from puf_simulation.experiments.monte_carlo import MonteCarloRunner

runner = MonteCarloRunner(cfg.synthetic, cfg.enrollment, cfg.reconstruction, cfg.crypto)
df = runner.run(noise_levels=[0.0, 0.02, 0.05, 0.1], trials_per_level=200, base_seed=1000)
print(df.groupby("noise_level")[["reconstruction_success", "key_reproducible", "ber"]].mean())
```

Feed the result straight into `puf_simulation.statistics.engine` (for
confidence intervals / export) or `puf_simulation.visualization.plots`
(for BER/FER-vs-noise figures) -- both consume this exact DataFrame shape.
