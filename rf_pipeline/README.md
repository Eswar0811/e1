# rf_pipeline -- RTL-SDR RF Fingerprinting Framework (Phase F)

Part of **EH-CLAP v3** (Energy Harvesting Cross-Layer Authentication
Protocol). The RTL-SDR hardware is not available yet. This package builds
the complete RF fingerprinting pipeline -- IQ ingestion, preprocessing,
synchronization, time-frequency transforms, feature extraction, CNN
training/inference, evaluation, analytics, visualization, and reporting --
against a configurable synthetic multi-device IQ generator, so every stage
can be developed, tested, and validated today, then pointed at real RTL-SDR
captures later with **no change to the processing pipeline**, only to
which `IQSource` produces the data.

See the sibling [`fog/`](../fog/) (laptop-side fog node + Phase C network
testbed) and [`puf_simulation/`](../puf_simulation/) (device-side SRAM PUF,
Phase D) packages for the rest of EH-CLAP v3's hardware-free simulation
story; this package is the RF-fingerprint half.

## Architecture

```
IQSource                    (rf_pipeline.io)                <-- swap this for RTL-SDR later
        |
Preprocessing               (rf_pipeline.preprocessing)      [DC offset, IQ imbalance, CFO, filter, normalize, AGC]
        |
Synchronization              (rf_pipeline.synchronization)    [energy detection, preamble correlation, burst extraction]
        |
Transforms                  (rf_pipeline.transforms)          [STFT, magnitude/log/power/phase spectrogram, mel]
        |
Feature Extraction           (rf_pipeline.features)            [raw_iq / spectrogram / log_spectrogram / statistical]
        |
CNN Training                (rf_pipeline.models, .training)   [baseline / lightweight / ResNet18 backbone]
        |
Inference                   (rf_pipeline.inference)            [predict / predict_batch / confidence / top_k]
        |
Evaluation                  (rf_pipeline.evaluation)           [accuracy/precision/recall/F1/ROC-AUC/confusion/latency]
        |
Analytics + Visualization    (rf_pipeline.analytics, .visualization)
        |
Reports                     (rf_pipeline.reports)              [Markdown + figures per run]
```

Every stage is independently importable/testable and operates on the
plain-data types `rf_pipeline.io.base.IQRecording` (raw/cleaned/synchronized
signal) and `rf_pipeline.inference.engine.PredictionResult` (a prediction).
**`IQRecording` is the seam**: `rf_pipeline.io` is the only layer that
knows where samples came from; everything after it just consumes the type.
See [Migrating to real hardware](#migrating-to-real-hardware).

| Directory | Responsibility |
|---|---|
| [`config/`](config/README.md) | Pydantic schemas + nine YAML files for every tunable |
| [`io/`](io/README.md) | **Phase F1** -- `IQSource` abstraction: synthetic/file/directory/SigMF sources + the RTL-SDR stub |
| [`preprocessing/`](preprocessing/README.md) | **Phase F2** -- DC offset, IQ imbalance, CFO correction, filtering, normalization, AGC, noise estimation |
| [`synchronization/`](synchronization/README.md) | **Phase F3** -- energy detection, preamble correlation, burst extraction |
| [`transforms/`](transforms/README.md) | **Phase F4** -- STFT + magnitude/log/power/phase spectrograms, optional mel filterbank |
| [`features/`](features/README.md) | **Phase F5** -- interchangeable feature extractors (raw IQ / spectrogram / log-spectrogram / statistical moments) |
| [`datasets/`](datasets/README.md) | **Phase F1/F6/F11** -- synthetic multi-device generator, splits, manifest/versioning, the torch `Dataset` wrapper |
| [`models/`](models/README.md) | **Phase F6** -- baseline/lightweight CNN + optional ResNet18 backbone |
| [`training/`](training/README.md) | **Phase F6** -- training loop, early stopping, LR scheduling, checkpoint/resume |
| [`inference/`](inference/README.md) | **Phase F7** -- `predict`/`predict_batch`/confidence/`top_k`/export |
| [`evaluation/`](evaluation/README.md) | **Phase F8** -- metrics + CSV/JSON/SQLite export |
| [`analytics/`](analytics/README.md) | pandas-based aggregation across evaluation runs |
| [`visualization/`](visualization/README.md) | **Phase F9** -- publication-quality figures (PNG/SVG/PDF, >=300 DPI) |
| [`reports/`](reports/README.md) | Per-run Markdown report + figure bundle |
| [`app/`](app/README.md) | **Phase F10** -- the `rfpipe` Typer CLI |
| [`scripts/`](scripts/README.md) | Standalone example scripts (no CLI) |
| [`tests/`](tests/README.md) | pytest suite, ~96% line coverage |
| [`docs/`](docs/README.md) | Architecture/developer/user/dataset/training/inference/API guides |
| [`data/`](data/) | Default (regenerable, gitignored) output location: `raw/`, `processed/`, `spectrograms/`, `models/`, `plots/`, `reports/`, `exports/` |

## Installation

From the repository root (this package shares `eh-clap-fog`'s virtualenv
and `pyproject.toml` with `fog/`/`puf_simulation/`):

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev,rf]"
```

`[rf]` (`torch`, `torchvision`, `scikit-learn`) is only needed for
`models`/`training`/`inference`/`evaluation`/`visualization` — `io` through
`features` work without it.

## Usage

```bash
# Phase F2/F3 -- IQ source -> preprocessing -> synchronization -> processed_dir/{train,val,test}
.venv/bin/python -m rf_pipeline.app.cli preprocess

# Phase F6 -- train the configured CNN architecture
.venv/bin/python -m rf_pipeline.app.cli train --run-id demo-run

# Phase F8 -- evaluate against the held-out test split
.venv/bin/python -m rf_pipeline.app.cli evaluate demo-run

# Phase F9 -- Markdown report + figures
.venv/bin/python -m rf_pipeline.app.cli report demo-run

# Phase F7 -- predict a single recording's source device
.venv/bin/python -m rf_pipeline.app.cli infer path/to/burst.npy --run-id demo-run
```

(Or `rfpipe ...` directly if the console script picked up correctly for
your Python build — see the repository root README's note about a known
editable-install quirk on very new interpreters.)

See [`app/README.md`](app/README.md) / [`docs/user_guide.md`](docs/user_guide.md)
for every command and [`scripts/full_pipeline_demo.py`](scripts/full_pipeline_demo.py)
for the same walkthrough via the plain Python API.

## Configuration

Nothing is hardcoded. Nine YAML files under [`config/`](config/) drive the
whole framework — `config.yaml` (paths, seed, active `source`),
`dataset.yaml` (synthetic generator + split), `preprocessing.yaml`,
`synchronization.yaml`, `transforms.yaml`, `features.yaml`, `model.yaml`,
`training.yaml`, `plots.yaml` — all validated by pydantic models in
`config/schema.py`. See [`config/README.md`](config/README.md).

## Testing

```bash
.venv/bin/python -m pytest rf_pipeline/tests -q
.venv/bin/python -m pytest rf_pipeline/tests -q --cov=rf_pipeline --cov-report=term-missing
```

~96% line coverage across every module, including a full CLI workflow test
(`preprocess -> train -> evaluate -> report -> infer`) via
`typer.testing.CliRunner`.

## Documentation

| Guide | Covers |
|---|---|
| [`docs/architecture.md`](docs/architecture.md) | Pipeline walkthrough, data model, the hardware cut-over seam |
| [`docs/user_guide.md`](docs/user_guide.md) | Every CLI command, end to end |
| [`docs/developer_guide.md`](docs/developer_guide.md) | Setup, testing, lint/format/type-check, extension conventions |
| [`docs/dataset_guide.md`](docs/dataset_guide.md) | The synthetic generator, splits/manifest, swapping in real IQ recordings |
| [`docs/training_guide.md`](docs/training_guide.md) | Feature/model selection, the training loop, checkpointing |
| [`docs/inference_guide.md`](docs/inference_guide.md) | Running inference, confidence scores, the future Fog integration point |
| [`docs/api_documentation.md`](docs/api_documentation.md) | Module index — what's where |

## Migrating to real hardware

When RTL-SDR captures become available, the **only** things that change:

1. **Data source**: implement `rf_pipeline.io.rtlsdr_source.RTLSDRIQSource`
   (constructor signature and `IQSource` contract are already final — see
   that module's docstring for the exact plan using `pyrtlsdr`) and set
   `source.type: rtlsdr` in `config/config.yaml`.
2. **Capture**: record IQ from the Heltec nodes; feed the recordings into
   `rfpipe preprocess` unchanged (or point `source.type: directory`/`sigmf`
   at saved files first, then switch to live `rtlsdr` once validated).
3. **Train/fine-tune**: `rfpipe train` on the real captures — nothing about
   the feature extractor, model architectures, or training loop needs to
   change; `num_classes`/`input_channels` are derived automatically.
4. **Integrate the confidence score**: `rf_pipeline.inference.InferenceEngine.predict()`'s
   `PredictionResult.confidence` is the number a future phase wires into
   `fog.auth.engine`'s authentication decision alongside the existing
   integrity/timestamp/nonce/sequence/tag checks — see
   [`docs/inference_guide.md`](docs/inference_guide.md#future-integration-the-fog-authentication-pipeline).
5. **Publication figures**: `rfpipe report` already produces
   publication-quality confusion matrices, ROC/PR curves, and training
   curves at >= 300 DPI for Experiments E3/E5 — same command, real data.

No changes are required to the preprocessing, synchronization, transforms,
feature extraction, model architecture, training loop, evaluation,
analytics, visualization, or reporting components — see
`docs/architecture.md` for the full justification of why each of those
stages is source-agnostic by construction.
