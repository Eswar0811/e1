# puf_simulation -- SRAM PUF Simulation & Validation Framework (Phase D)

Part of **EH-CLAP v3** (Energy Harvesting Cross-Layer Authentication
Protocol). The ESP32 firmware's SRAM Physical Unclonable Function is not
available on real hardware yet. This package reproduces its enrollment and
reconstruction algorithms against a configurable synthetic SRAM startup
model so the protocol, the helper-data format, and the key-derivation path
can be validated, statistically characterized, and integration-tested today
-- and then pointed at real ESP32 captures later with **no change to the
processing pipeline**, only to where `SRAMImage` data comes from.

See the sibling [`fog/`](../fog/) package (the laptop-side fog node and
Phase C network testbed) for the rest of EH-CLAP v3's hardware-free
simulation story; this package is the device-side PUF half.

## Architecture

```
Synthetic SRAM Generator   (puf_simulation.synthetic)      <-- swap this for a real capture reader
        |
Enrollment Engine          (puf_simulation.enrollment.engine)
        |
Reliability Analyzer       (puf_simulation.enrollment.reliability)
        |
Helper Data Generator      (puf_simulation.helper_data.generator)   [code-offset fuzzy extractor]
        |
ECC Layer                  (puf_simulation.helper_data.ecc)         [repetition / BCH / Reed-Solomon]
        |
Binary / JSON / C-header / NVS export   (puf_simulation.helper_data.export)
        |
Reconstruction Engine      (puf_simulation.reconstruction.engine)
        |
Device Key Derivation      (puf_simulation.crypto.kdf)              [HKDF-SHA256 / SHA-256]
        |
Monte Carlo Sweeps         (puf_simulation.experiments.monte_carlo)
        |
Statistics Engine          (puf_simulation.statistics.engine)
        |
Visualization              (puf_simulation.visualization.plots)
```

Every stage is independently importable/testable and operates on the
plain-data types in `puf_simulation.core.models`
(`SRAMImage` -> `EnrollmentResult` -> `HelperData` -> `ReconstructionResult`
-> `DeviceKey`). **`SRAMImage` is the seam**: the synthetic generator is the
only module that fabricates one from randomness; everything after it just
consumes the type. See [Migrating to real hardware](#migrating-to-real-hardware).

| Directory | Responsibility |
|---|---|
| [`config/`](config/README.md) | Pydantic schemas + six YAML files for every tunable |
| [`core/`](core/README.md) | Shared data models (`SRAMImage`, `EnrollmentResult`, `HelperData`, ...) + numeric primitives |
| [`synthetic/`](synthetic/README.md) | **Phase D1** -- configurable SRAM startup model, noise/environment injection, dataset export |
| [`enrollment/`](enrollment/README.md) | **Phase D2/D3** -- majority-vote enrollment + per-cell reliability analysis/classification |
| [`helper_data/`](helper_data/README.md) | **Phase D4** -- code-offset fuzzy extractor + binary/JSON/C-header/NVS export |
| [`helper_data/ecc/`](helper_data/ecc/README.md) | **Phase D5** -- pluggable ECC backends (repetition implemented; BCH/Reed-Solomon placeholder interfaces) |
| [`reconstruction/`](reconstruction/README.md) | **Phase D6** -- recovers the enrolled secret from a noisy capture + helper data |
| [`crypto/`](crypto/README.md) | **Phase D7** -- HKDF-SHA256/SHA-256 device key derivation, constant-time verification |
| [`experiments/`](experiments/README.md) | **Phase D8/D9** -- noise injection + the Monte Carlo trial runner |
| [`statistics/`](statistics/README.md) | **Phase D10** -- descriptive stats, confidence intervals, CSV/SQLite/JSON export |
| [`visualization/`](visualization/README.md) | **Phase D11** -- publication-quality figures (PNG/SVG/PDF, >=300 DPI) |
| [`app/`](app/README.md) | **Phase D12** -- the `pufsim` Typer CLI |
| [`scripts/`](scripts/README.md) | Standalone example scripts (no CLI) |
| [`tests/`](tests/README.md) | pytest suite, ~97% line coverage |
| [`docs/`](docs/README.md) | Architecture/algorithm/user/developer/configuration guides |
| [`datasets/`](datasets/README.md), [`reports/`](reports/README.md) | Default (regenerable) output locations |

## Installation

From the repository root (this package shares `eh-clap-fog`'s virtualenv
and `pyproject.toml` with `fog/`):

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

## Usage

```bash
# Phase D1 -- fabricate a synthetic device, capture 20 power-up images
.venv/bin/python -m puf_simulation.app.cli generate --count 20

# Phase D2-D5 -- enroll it and publish helper data (binary/JSON/C-header/NVS)
.venv/bin/python -m puf_simulation.app.cli enroll

# Phase D6/D7 -- reconstruct from a noisy re-capture, derive the device key
.venv/bin/python -m puf_simulation.app.cli reconstruct puf_simulation/datasets/seed-42/helper.json \
    --random-flip-prob 0.03

# Phase D8/D9 -- a Monte Carlo noise sweep
.venv/bin/python -m puf_simulation.app.cli simulate --noise-levels 0,0.02,0.05,0.1 --trials-per-level 200

# Phase D10/D11 -- statistics + the full figure suite
.venv/bin/python -m puf_simulation.app.cli report
```

(Or `pufsim ...` directly if the console script picked up correctly for
your Python build -- see the note in the repository root README about a
known editable-install quirk on very new interpreters; `python -m
puf_simulation.app.cli ...` always works.)

See [`app/README.md`](app/README.md) for every command and
[`scripts/full_pipeline_demo.py`](scripts/full_pipeline_demo.py) for the
same walkthrough via the plain Python API.

## Configuration

Nothing is hardcoded. Six YAML files under [`config/`](config/) drive the
whole framework -- `config.yaml` (paths + seed), `synthetic.yaml` (memory
size, cell-mix, environment model), `enrollment.yaml` (boot count,
reliability thresholds), `reconstruction.yaml` (ECC selection, Monte Carlo
defaults), `crypto.yaml` (KDF algorithm, key length), `plots.yaml` (DPI,
formats, palette) -- all validated by pydantic models in
`config/schema.py`. See [`docs/configuration_guide.md`](docs/configuration_guide.md).

## Testing

```bash
.venv/bin/python -m pytest puf_simulation/tests -q
.venv/bin/python -m pytest puf_simulation/tests -q --cov=puf_simulation --cov-report=term-missing
```

~97% line coverage across every module (synthetic generation, enrollment,
reliability classification, the ECC abstraction, helper-data generation and
all four export formats, reconstruction success/failure paths, key
derivation, the Monte Carlo runner, statistics, visualization, and the CLI).

## Documentation

| Guide | Covers |
|---|---|
| [`docs/architecture.md`](docs/architecture.md) | Pipeline walkthrough, data model, the hardware cut-over seam |
| [`docs/algorithms.md`](docs/algorithms.md) | The physical model, majority-vote enrollment, code-offset fuzzy extractor, ECC math, in enough detail to reimplement in firmware |
| [`docs/user_guide.md`](docs/user_guide.md) | Every CLI command, end to end |
| [`docs/developer_guide.md`](docs/developer_guide.md) | Setup, testing, lint/format/type-check, extension conventions |
| [`docs/configuration_guide.md`](docs/configuration_guide.md) | Every field in every one of the six YAML files |
| [`docs/simulation_guide.md`](docs/simulation_guide.md) | The synthetic SRAM model in depth: cell physics, noise, Monte Carlo design |

## Migrating to real hardware

When ESP32 SRAM captures become available, the **only** things that change:

1. **Data source**: replace `puf_simulation.synthetic.generator.SRAMGenerator`
   calls with a reader that turns real cold-boot SRAM dumps into
   `puf_simulation.core.models.SRAMImage` objects (same fields: `bits`,
   `memory_size_bytes`, `boot_index`, `seed`/device id, `source="hardware"`).
   `EnrollmentEngine.enroll_from_images()` and
   `ReconstructionEngine.reconstruct()` already accept `SRAMImage` from any
   source -- they were never given a synthetic-only signature.
2. **Enrollment**: run `EnrollmentEngine.enroll_from_images()` over N real
   cold boots instead of `SRAMGenerator.generate_boots()`'s output.
3. **Helper-data storage**: use `helper_data.export.export_nvs_image()`'s
   key layout as the firmware's `nvs_set_blob` calls (namespace `"puf"`);
   or embed `export_c_header()`'s output at compile time for a
   provisioning-time-only device.
4. **Key parity**: derive the device key from firmware's own ECC-decoded
   secret via the *same* `crypto.kdf.derive_key()` algorithm and config
   (`crypto.yaml`) and confirm `DeviceKey.fingerprint()` (or the full key,
   out of band) matches between this framework and firmware -- that
   equality is the acceptance test for "the algorithms match."
5. **Compare against the simulation baseline**: run the same
   `experiments.monte_carlo` / `statistics.engine` / `visualization.plots`
   pipeline over real-hardware trial data (once collected into the same
   trial-DataFrame shape) and diff its BER/FER/reliable-bit-count figures
   against the synthetic-model runs already in `reports/`.

No changes are required to the enrollment pipeline, reconstruction logic,
helper-data format, key-derivation interface, statistics engine,
visualization tools, or CLI -- see `docs/architecture.md` for the full
justification of why each of those stages is source-agnostic by
construction.
