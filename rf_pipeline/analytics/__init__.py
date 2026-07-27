"""pandas-based aggregation across evaluation runs stored in the SQLite database."""

from rf_pipeline.analytics.summary import (
    best_run,
    latency_percentiles,
    load_predictions,
    load_runs,
    per_device_confusion,
    summarize_runs_by_architecture,
)

__all__ = [
    "best_run",
    "latency_percentiles",
    "load_predictions",
    "load_runs",
    "per_device_confusion",
    "summarize_runs_by_architecture",
]
