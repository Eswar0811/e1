# API Documentation

This page is a map of what's where; every public class/function has at
least a one-line docstring, and each package's `README.md` has a worked
example. There is no separate hand-maintained API reference to keep in
sync with the code — read the module docstring plus the linked `README.md`
for the authoritative per-class/per-method contract.

To generate an HTML API reference via Sphinx (`autodoc` + `napoleon`,
Google-style docstrings), extend the existing shared build at
`fog/docs/sphinx/` — add `rf_pipeline.*` `automodule::` blocks to a new
`fog/docs/sphinx/modules/rf_pipeline.rst` (following the pattern in e.g.
`fog/docs/sphinx/modules/io.rst`) and a `modules/rf_pipeline` entry to that
directory's `index.rst` toctree, then:

```bash
.venv/bin/pip install -e ".[docs]"
.venv/bin/sphinx-build -b html fog/docs/sphinx fog/docs/sphinx/_build/html
```

## Module index

| Package | Key public API | Reference |
|---|---|---|
| `rf_pipeline.config` | `load_full_config`, `RFPipelineConfig`, every `*Config` pydantic model | [`config/README.md`](../config/README.md) |
| `rf_pipeline.io` | `IQSource` (ABC), `IQRecording`, `create_iq_source`, five concrete sources | [`io/README.md`](../io/README.md) |
| `rf_pipeline.preprocessing` | `PreprocessingPipeline`, `remove_dc_offset`, `correct_iq_imbalance`, `estimate_cfo_hz`/`correct_frequency_offset`, `bandpass_filter`, `normalize`, `apply_agc`, `estimate_noise_floor`/`estimate_snr_db` | [`preprocessing/README.md`](../preprocessing/README.md) |
| `rf_pipeline.synchronization` | `SynchronizationPipeline`, `detect_energy_regions`, `find_preamble_start`, `align_to_reference`, `extract_bursts` | [`synchronization/README.md`](../synchronization/README.md) |
| `rf_pipeline.transforms` | `compute_stft`, `compute_spectrogram`, `spectrogram_from_stft`, `apply_mel_filterbank` | [`transforms/README.md`](../transforms/README.md) |
| `rf_pipeline.features` | `FeatureExtractor` (ABC), `create_feature_extractor`, four concrete extractors | [`features/README.md`](../features/README.md) |
| `rf_pipeline.datasets` | `SyntheticDeviceGenerator`, `DeviceFingerprint`, `stratified_split`, `DatasetManifest`/`build_manifest`, `RFFingerprintDataset`/`build_label_index` | [`datasets/README.md`](../datasets/README.md) |
| `rf_pipeline.models` | `create_model`, `BaselineCNN`, `LightweightCNN`, `ResNet18Backbone`, `resolve_device`/`count_parameters` | [`models/README.md`](../models/README.md) |
| `rf_pipeline.training` | `Trainer`, `TrainingHistory`/`EpochMetrics`, `EarlyStopping`, `set_seed` | [`training/README.md`](../training/README.md) |
| `rf_pipeline.inference` | `InferenceEngine`, `PredictionResult`, `softmax_probabilities`, `top_k` | [`inference/README.md`](../inference/README.md) |
| `rf_pipeline.evaluation` | `compute_metrics`, `EvaluationMetrics`, `export_metrics_csv`/`export_metrics_json`/`export_metrics_sqlite`, `init_db`/`insert_evaluation_run` | [`evaluation/README.md`](../evaluation/README.md) |
| `rf_pipeline.analytics` | `load_runs`/`load_predictions`, `summarize_runs_by_architecture`, `best_run`, `per_device_confusion`, `latency_percentiles` | [`analytics/README.md`](../analytics/README.md) |
| `rf_pipeline.visualization` | Eight `plot_*` chart functions, `save_figure`, `palette` | [`visualization/README.md`](../visualization/README.md) |
| `rf_pipeline.reports` | `generate_run_report`, `ReportPaths` | [`reports/README.md`](../reports/README.md) |
| `rf_pipeline.app` | `app` — the Typer CLI object | [`app/README.md`](../app/README.md), [`user_guide.md`](user_guide.md) |

## Docstring conventions

Every public class and function has at minimum a one-line summary; anything
non-obvious (a hidden constraint, an intentional simplification, a subtle
invariant, a workaround for a specific numerical issue) gets a longer
docstring explaining *why*, not what — see e.g. `models/baseline_cnn.py`'s
module docstring on why it avoids `MaxPool2d`, or
`preprocessing/noise_estimation.py`'s on the Parseval scaling it relies on.
