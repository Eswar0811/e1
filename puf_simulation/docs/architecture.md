# Architecture

## Pipeline

```
SRAMImage (synthetic today, real ESP32 capture later)
        |
        v
EnrollmentEngine.enroll_from_images()      -> EnrollmentResult
        |    (majority vote + ReliabilityAnalyzer per cell)
        v
HelperDataGenerator.generate()             -> (HelperData, secret_bits)
        |    (code-offset fuzzy extractor over an ECCCode backend)
        v
helper_data.export.*                       -> binary / JSON / C header / NVS image
        |
        |   ... time passes, device reboots under different conditions ...
        v
ReconstructionEngine.reconstruct()         -> ReconstructionResult
        |    (candidate codeword = helper_bits XOR noisy_image.bits[positions];
        |     ecc.decode() -> candidate secret; success iff SHA-256(candidate) ==
        |     helper.secret_checksum)
        v
crypto.kdf.derive_key()                    -> DeviceKey
```

`experiments.monte_carlo.MonteCarloRunner` drives many (enroll,
noisy-reconstruct) trials across a noise-level grid;
`statistics.engine.StatisticsEngine` and `visualization.plots` turn the
resulting DataFrame into confidence intervals and figures.

## Data model (`puf_simulation.core.models`)

- **`SRAMImage`** -- one power-up capture: a flat 0/1 bit array plus
  `memory_size_bytes`, `boot_index`, `seed`, environmental metadata, and a
  `source` tag (`"synthetic"` today). This is the seam described below.
- **`EnrollmentResult`** -- per-cell majority bit, reliability mask,
  five-tier classification, confidence/flip-probability/entropy/CI arrays,
  and `EnrollmentMetadata` (device id, boot count, seed, reliable bit
  count, timestamp).
- **`HelperData`** -- public, non-secret: the reliable cell `positions`
  used, the XOR `helper_bits`, and a SHA-256 `secret_checksum` used only to
  *verify* (never recover) a reconstruction.
- **`ReconstructionResult`** -- success flag, recovered secret (`None` on
  failure), residual-error counts, confidence, and a diagnostics dict.
- **`DeviceKey`** -- derived key bytes + length + algorithm; `__repr__`
  never prints key material, only a non-secret fingerprint.

## Why the pipeline is source-agnostic by construction

Every stage after `synthetic.generator.SRAMGenerator` is written against
`SRAMImage`/`EnrollmentResult`/`HelperData`, never against "how the bits
were produced":

- `EnrollmentEngine.enroll_from_boots()` is the pure algorithm over a raw
  `(boot_count, num_bits)` matrix; `enroll_from_images()` just stacks a
  `list[SRAMImage]` into that matrix. Neither cares whether the images came
  from `SRAMGenerator.generate_boots()` or a firmware/serial reader.
- `HelperDataGenerator` and `ReconstructionEngine` only ever read
  `EnrollmentResult.reliability_mask`/`reference_response` and
  `SRAMImage.bits` -- again, agnostic to origin.
- `crypto.kdf.derive_key()` takes `secret_bits` + `CryptoConfig`, nothing
  about SRAM at all.

This is what makes the migration in the top-level README's "Migrating to
real hardware" section a data-source swap rather than a pipeline rewrite.

## Reproducibility discipline

Every random stream in the framework is derived from an explicit seed via
`numpy.random.SeedSequence` with a **distinct, non-overlapping
`spawn_key`** per purpose:

- `SRAMGenerator._boot_rng(seed, boot_index)` uses `spawn_key=(boot_index,)`.
- `MonteCarloRunner` uses a sentinel `spawn_key=(2**32 - 1,)` for the
  helper-data secret draw, chosen to sit far above any realistic
  `boot_index` so it can never collide with a device's own boot streams.
- The CLI's `enroll` command uses a different sentinel
  (`2**32 - 2`) for the same reason.

This matters because a naive `numpy.random.default_rng((seed, 0))` **silently
collapses to the same stream as `default_rng(seed)`** -- see the regression
test `tests/test_synthetic_generator.py::test_boot_zero_is_not_correlated_with_fabrication_stream`
and the docstring on `SRAMGenerator._boot_rng` for the full explanation.
Getting this wrong would correlate "random" secrets or boot patterns with
each other in ways that undermine both statistical validity and, in a real
deployment, the PUF's unpredictability guarantees.
