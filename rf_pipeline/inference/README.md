# rf_pipeline/inference

Phase F7. `InferenceEngine` wraps a trained model + the same
`FeatureExtractor` it was trained with + a label index, and turns
`IQRecording`s into `PredictionResult`s.

## Example

```python
from rf_pipeline.inference import InferenceEngine

engine = InferenceEngine(model, extractor, index_to_label={v: k for k, v in label_to_index.items()})
result = engine.predict(recording)
print(result.predicted_label, result.confidence, result.latency_ms)
print(engine.top_k(result, k=3))

engine.export_results(results, Path("rf_pipeline/data/exports/predictions.csv"), ExportFormat.CSV)
```

`predict()` measures true single-item end-to-end latency; `predict_batch()`
runs one batched forward pass and reports each item's share of the batch
wall time (throughput-oriented). This is the integration point for the Fog
authentication pipeline in a future phase — `PredictionResult.confidence`
is the number that would feed EH-CLAP's authentication decision.
