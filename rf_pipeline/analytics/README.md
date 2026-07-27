# rf_pipeline/analytics

pandas-based aggregation over `rf_pipeline.evaluation`'s SQLite database —
mirrors `fog/analytics/statistics.py`'s role for the fog pipeline. Reads,
never writes: `rf_pipeline.evaluation.db` owns the schema.

## Example

```python
from rf_pipeline.analytics import load_runs, load_predictions, summarize_runs_by_architecture, best_run, per_device_confusion

runs = load_runs(Path(cfg.app.paths.db_path))
print(summarize_runs_by_architecture(runs))
print(best_run(runs, by="accuracy"))

preds = load_predictions(Path(cfg.app.paths.db_path), run_id="run-001")
print(per_device_confusion(preds))
```
