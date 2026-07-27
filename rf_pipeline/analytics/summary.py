"""pandas-based aggregation across evaluation runs (Phase F8/F9 support)."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

import pandas as pd


def load_runs(db_path: Path) -> pd.DataFrame:
    with closing(sqlite3.connect(db_path)) as conn:
        return pd.read_sql_query("SELECT * FROM evaluation_runs ORDER BY created_at", conn)


def load_predictions(db_path: Path, run_id: str | None = None) -> pd.DataFrame:
    query = "SELECT * FROM predictions"
    params: tuple[str, ...] = ()
    if run_id is not None:
        query += " WHERE run_id = ?"
        params = (run_id,)
    with closing(sqlite3.connect(db_path)) as conn:
        return pd.read_sql_query(query, conn, params=params)


def summarize_runs_by_architecture(runs: pd.DataFrame) -> pd.DataFrame:
    """Mean/std of each metric, grouped by ``model_architecture`` — compares architectures across runs."""
    metrics = ["accuracy", "precision_macro", "recall_macro", "f1_macro", "roc_auc_macro", "mean_latency_ms"]
    return runs.groupby("model_architecture")[metrics].agg(["mean", "std", "count"])


def best_run(runs: pd.DataFrame, by: str = "accuracy") -> pd.Series:
    if runs.empty:
        raise ValueError("no evaluation runs to select from")
    return runs.loc[runs[by].idxmax()]


def per_device_confusion(predictions: pd.DataFrame) -> pd.DataFrame:
    """Crosstab of true vs. predicted label — a pandas-native view of the confusion matrix."""
    return pd.crosstab(predictions["true_label"], predictions["predicted_label"])


def latency_percentiles(
    predictions: pd.DataFrame, percentiles: tuple[float, ...] = (0.5, 0.9, 0.95, 0.99)
) -> pd.Series:
    return predictions["latency_ms"].quantile(list(percentiles))
