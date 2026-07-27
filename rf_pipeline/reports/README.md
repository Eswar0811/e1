# rf_pipeline/reports

`generate_run_report()` assembles one `reports_dir/<run_id>/report.md` plus
its figures (confusion matrix, ROC/PR curves, training curves if available)
by calling `rf_pipeline.visualization.plots` directly — no chart logic is
duplicated here, this module only writes the Markdown that stitches them
together with the summary metrics table.

## Example

```python
from rf_pipeline.reports import generate_run_report

generate_run_report(
    run_id="run-001", metrics=metrics, results=results, history=history,
    output_dir=Path(cfg.app.paths.reports_dir) / "run-001",
    plots_config=cfg.plots, dataset_name=cfg.dataset.dataset_name,
    model_architecture=cfg.model.architecture.value,
)
```
