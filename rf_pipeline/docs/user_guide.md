# User Guide

Every `rfpipe` command, end to end. All commands accept `--config <path>`
(default `rf_pipeline/config/config.yaml`); use it to point at an isolated
set of YAML files for a specific experiment without touching the defaults —
see `rf_pipeline/tests/test_cli.py`'s `cli_config` fixture for a worked
example that builds a full tmp-path config tree.

## `rfpipe preprocess`

Reads every recording from the configured `source` (`synthetic` by
default), runs the preprocessing chain then synchronization, and writes
each resulting burst as a `.npy` file under
`processed_dir/{train,val,test}/<device_label>/burst_NNNNN.npy`, plus a
`manifest.json` (dataset name/version/seed/labels/split sizes).

```bash
rfpipe preprocess
```

Prints a per-split recording-count table and the discovered label list.

## `rfpipe train --run-id <id>`

Loads `processed_dir/{train,val}`, builds the feature extractor from
`features.yaml`/`transforms.yaml`, trains the architecture selected in
`model.yaml` per `training.yaml`'s schedule/early-stopping, and writes
`models_dir/<run_id>/{best.pt,last.pt,labels.json,model_config.json,history.json}`.

```bash
rfpipe train --run-id demo-run
```

`--run-id` defaults to a random `run-<8 hex chars>` if omitted. `best.pt` is
always the lowest-val-loss checkpoint; `last.pt` is overwritten every
`checkpoint_every_epochs` epochs and is what `Trainer.load_checkpoint()`
resumes from.

## `rfpipe evaluate <run_id>`

Loads the trained run, runs `InferenceEngine.predict_batch()` against
`processed_dir/test`, computes `EvaluationMetrics`, and writes
`reports_dir/<run_id>/metrics.{csv,json}` plus a row in the SQLite
`evaluation_runs`/`predictions` tables at `paths.db_path`.

```bash
rfpipe evaluate demo-run
```

Prints accuracy/precision/recall/F1/ROC-AUC/mean-latency in a table.

## `rfpipe report <run_id>`

Same evaluation as above, plus a full Markdown report + figure bundle
(confusion matrix, ROC curves, PR curves, training curves if
`history.json` exists) via `rf_pipeline.reports.generate_run_report()`,
written to `reports_dir/<run_id>/report.md`.

```bash
rfpipe report demo-run
```

## `rfpipe infer <iq_path> --run-id <id>`

Loads a single IQ recording (`.npy` by default; `--encoding cf32`/`cs16`
for raw files), runs it through the *same* preprocessing/synchronization
pipeline used at training time, then predicts.

```bash
rfpipe infer rf_pipeline/data/processed/test/device_001/burst_00007.npy --run-id demo-run
rfpipe infer capture.cf32 --encoding cf32 --run-id demo-run --top-k 5
```

Prints the predicted label, confidence, latency, and top-k probabilities.
This is the CLI-level preview of the call `InferenceEngine.predict()` makes
— the same call the Fog authentication pipeline will make in a future
phase (see `docs/inference_guide.md`).

## `rfpipe show-config`

Prints the fully resolved, merged configuration (all nine YAML files) —
useful for confirming `--config` overrides took effect before a long run.

```bash
rfpipe show-config
```

## A full run

```bash
rfpipe preprocess
rfpipe train --run-id exp-01
rfpipe evaluate exp-01
rfpipe report exp-01
open rf_pipeline/data/reports/exp-01/report.md
```
