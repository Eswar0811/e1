# Inference Guide

## Basic usage

```python
from rf_pipeline.inference import InferenceEngine

engine = InferenceEngine(model, feature_extractor, index_to_label)
result = engine.predict(recording)

print(result.predicted_label, result.confidence, result.latency_ms)
print(engine.top_k(result, k=3))
```

`predict()` runs the *same* `FeatureExtractor` the model was trained with
against the recording, then a single forward pass. `latency_ms` is true
end-to-end wall time for that one call — use it, not `predict_batch()`'s
per-item share, when characterizing single-shot inference latency (e.g. for
an authentication-path budget).

`predict_batch()` runs one batched forward pass for throughput and reports
each item's share of the batch's wall time — use it for offline evaluation
over many recordings (`rfpipe evaluate` uses this).

## Confidence

`PredictionResult.confidence` is the winning class's softmax probability
(`rf_pipeline.inference.confidence.softmax_probabilities()`, temperature
1.0 by default). Pass `temperature > 1.0` to soften an overconfident
model's distribution (useful if you're calibrating a downstream threshold
against a validation set — see `rf_pipeline/tests/test_inference.py::test_softmax_temperature_flattens_distribution`
for the effect).

`result.probabilities` is the full label -> probability dict;
`engine.top_k(result, k)` sorts it descending.

## Preprocessing before inference matters

A recording must go through the *same* preprocessing/synchronization chain
used to build the training data before feature extraction — `rfpipe infer`
does this for you:

```python
cleaned = PreprocessingPipeline(cfg.preprocessing).run(recording)
bursts = SynchronizationPipeline(cfg.synchronization).extract_bursts(cleaned)
result = engine.predict(bursts[0] if bursts else cleaned)
```

Skipping this (predicting directly on a raw, un-synchronized capture) will
generally hurt accuracy — the model never saw noise-guard-padded, unfiltered
input during training.

## Exporting predictions

```python
from rf_pipeline.config.schema import ExportFormat

engine.export_results(results, Path("predictions.csv"), ExportFormat.CSV)
engine.export_results(results, Path("predictions.json"), ExportFormat.JSON)
```

`ExportFormat.SQLITE` is intentionally not supported here — use
`rf_pipeline.evaluation.export_metrics_sqlite()` instead, which stores
per-sample predictions alongside the run's aggregate metrics in one
queryable database (see `docs/user_guide.md`'s `rfpipe evaluate`).

## Future integration: the Fog authentication pipeline

Per this project's Phase F objective, `InferenceEngine.predict()`'s
`PredictionResult.confidence` is the number a future phase will feed into
EH-CLAP's authentication decision alongside the existing
integrity/timestamp/nonce/sequence/tag checks in `fog.auth.engine`. Nothing
in `rf_pipeline` currently imports from or writes to `fog` — that wiring
(reading a `PredictionResult` where `fog`'s `PacketProcessor` currently
only sees protocol-level checks) is out of scope for this phase and left
for when RTL-SDR captures of the real Heltec nodes are available to
train/validate against.
