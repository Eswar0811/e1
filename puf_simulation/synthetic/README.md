# puf_simulation/synthetic (Phase D1)

The configurable SRAM startup model -- the only package that fabricates
simulated device physics or randomness for it. Everything downstream
consumes `puf_simulation.core.models.SRAMImage`.

- `generator.py` -- `SRAMGenerator(config: SyntheticConfig)`. On
  construction, fabricates a fixed `CellProfile` (intrinsic bias + stability
  category per cell) from `config.seed` -- analogous to a real chip's fixed
  threshold-voltage mismatch. `generate_ideal_image()` returns the
  noise-free power-up pattern; `generate_boot(boot_index, ...)` returns one
  reproducible, independently-seeded noisy capture, optionally under
  temperature/voltage/aging stress and/or an injected `NoiseProfile`.
- `noise.py` -- `NoiseProfile` (random-flip + burst-error injection) and the
  temperature/voltage/aging multiplier functions applied to each cell's base
  flip probability.
- `export.py` -- write a list of `SRAMImage` to NumPy (`.npy`), CSV, JSON,
  or raw packed-bit binary, plus a NumPy loader.

Supported `memory_size_bytes`: 256, 512, 1024, 2048, 4096, 8192.

## Reproducibility

Every stream (cell fabrication, each boot index) is derived from
`config.seed` via `numpy.random.SeedSequence` with a distinct `spawn_key`
per purpose -- see the comment on `SRAMGenerator._boot_rng` for why a naive
`default_rng((seed, 0))` is *not* safe (it silently collapses to the same
stream as `default_rng(seed)`). Same seed + same boot index always produces
the same image.

## Example

```python
from puf_simulation.config.schema import SyntheticConfig
from puf_simulation.synthetic.generator import SRAMGenerator
from puf_simulation.synthetic.noise import NoiseProfile

gen = SRAMGenerator(SyntheticConfig(memory_size_bytes=1024, seed=7))
ideal = gen.generate_ideal_image()
boots = gen.generate_boots(20)                                    # enrollment-style capture set
noisy = gen.generate_boot(999, noise=NoiseProfile(random_flip_prob=0.05))  # a noisier re-capture
```
