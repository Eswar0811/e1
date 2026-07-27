# rf_pipeline/evaluation

Phase F8. `compute_metrics()` turns a batch of `inference.PredictionResult`
(every one needs a `true_label`) into accuracy, macro precision/recall/F1,
macro ROC-AUC (one-vs-rest via `scikit-learn`), a confusion matrix,
per-device accuracy, and latency percentiles.

## Example

```python
from rf_pipeline.evaluation import compute_metrics, export_metrics_csv, export_metrics_json, export_metrics_sqlite

metrics = compute_metrics(results, labels=sorted(label_to_index))
export_metrics_json(metrics, Path("rf_pipeline/data/reports/run-001/metrics.json"))
export_metrics_csv(metrics, Path("rf_pipeline/data/reports/run-001/metrics.csv"))
export_metrics_sqlite(metrics, results, Path(cfg.app.paths.db_path), run_id="run-001",
                       dataset_name=cfg.dataset.dataset_name, model_architecture=cfg.model.architecture.value)
```

`db.py` is plain `sqlite3` (no ORM) with two tables: `evaluation_runs` (one
row per run, scalar metrics + JSON-encoded confusion matrix/labels) and
`predictions` (one row per sample, for later per-sample analysis in
`rf_pipeline.analytics`).
