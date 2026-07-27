# rf_pipeline/config

Pydantic schemas (`schema.py`) + YAML loading (`loader.py`) for every tunable
in the framework. Nothing outside this package should hardcode a parameter —
it should be a field on one of these models, set in one of the nine YAML
files here.

| File | Validates |
|---|---|
| `config.yaml` | `AppConfig` — project identity, seed, data paths, active `source` (`synthetic`/`file`/`directory`/`sigmf`/`rtlsdr`), paths to the other eight files |
| `dataset.yaml` | `DatasetConfig` — synthetic multi-device generator params, train/val/test split |
| `preprocessing.yaml` | `PreprocessingConfig` — DC offset, IQ imbalance, frequency correction, filtering, normalization, AGC, and the ordered `chain` that runs them |
| `synchronization.yaml` | `SynchronizationConfig` — energy detection, preamble correlation, burst extraction |
| `transforms.yaml` | `TransformConfig` — STFT size/hop/window, spectrogram mode, optional mel |
| `features.yaml` | `FeatureConfig` — active `FeatureExtractor` and its parameters |
| `model.yaml` | `ModelConfig` — CNN architecture, channels, classes, dropout |
| `training.yaml` | `TrainingConfig` — epochs, batch size, optimizer, LR schedule, early stopping |
| `plots.yaml` | `PlotsConfig` — DPI (>= 300), output formats, figure size, palette |

Every model uses `extra="forbid"` (a typo in YAML fails loudly, not
silently) and is validated eagerly on load.

## Example

```python
from rf_pipeline.config.loader import load_full_config

cfg = load_full_config()  # rf_pipeline/config/config.yaml + everything it references
print(cfg.dataset.synthetic.num_devices, cfg.training.epochs)
```

Pass a custom `config.yaml` path to run an isolated experiment without
touching the defaults: `load_full_config(Path("experiments/high_snr/config.yaml"))`.

## Hardware cut-over

Only `source.type`/`source.params` in `config.yaml` need to change when the
RTL-SDR arrives (`type: rtlsdr` plus its device/gain/frequency params). Every
other file — preprocessing, synchronization, transforms, features, model,
training, plots — stays as-is; see `rf_pipeline/docs/architecture.md`.
