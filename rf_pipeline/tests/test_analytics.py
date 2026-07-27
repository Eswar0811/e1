from __future__ import annotations

from pathlib import Path

import pytest

from rf_pipeline.analytics.summary import (
    best_run,
    latency_percentiles,
    load_predictions,
    load_runs,
    per_device_confusion,
    summarize_runs_by_architecture,
)
from rf_pipeline.evaluation.exporters import export_metrics_sqlite
from rf_pipeline.evaluation.metrics import compute_metrics
from rf_pipeline.inference.engine import PredictionResult


def _seed_db(db_path: Path) -> None:
    results_a = [
        PredictionResult("x", 0.9, {"x": 0.9, "y": 0.1}, latency_ms=1.0, true_label="x"),
        PredictionResult("y", 0.6, {"x": 0.4, "y": 0.6}, latency_ms=2.0, true_label="y"),
    ]
    results_b = [
        PredictionResult("x", 0.55, {"x": 0.55, "y": 0.45}, latency_ms=3.0, true_label="y"),
        PredictionResult("y", 0.9, {"x": 0.1, "y": 0.9}, latency_ms=4.0, true_label="y"),
    ]
    export_metrics_sqlite(compute_metrics(results_a, ["x", "y"]), results_a, db_path, "run-a", "ds", "lightweight_cnn")
    export_metrics_sqlite(compute_metrics(results_b, ["x", "y"]), results_b, db_path, "run-b", "ds", "baseline_cnn")


def test_load_runs_and_predictions(tmp_path: Path):
    db_path = tmp_path / "rf.db"
    _seed_db(db_path)
    runs = load_runs(db_path)
    assert len(runs) == 2
    assert set(runs["run_id"]) == {"run-a", "run-b"}

    preds = load_predictions(db_path)
    assert len(preds) == 4
    preds_a = load_predictions(db_path, run_id="run-a")
    assert len(preds_a) == 2


def test_summarize_runs_by_architecture(tmp_path: Path):
    db_path = tmp_path / "rf.db"
    _seed_db(db_path)
    runs = load_runs(db_path)
    summary = summarize_runs_by_architecture(runs)
    assert "lightweight_cnn" in summary.index
    assert "baseline_cnn" in summary.index


def test_best_run_picks_highest_accuracy(tmp_path: Path):
    db_path = tmp_path / "rf.db"
    _seed_db(db_path)
    runs = load_runs(db_path)
    best = best_run(runs, by="accuracy")
    assert best["run_id"] == "run-a"  # run-a: 1/2 correct at 1.0 conf vs run-b 1/2 -- tie broken by idxmax order


def test_best_run_raises_on_empty():
    import pandas as pd

    with pytest.raises(ValueError):
        best_run(pd.DataFrame())


def test_per_device_confusion(tmp_path: Path):
    db_path = tmp_path / "rf.db"
    _seed_db(db_path)
    preds = load_predictions(db_path)
    crosstab = per_device_confusion(preds)
    assert crosstab.values.sum() == 4


def test_latency_percentiles(tmp_path: Path):
    db_path = tmp_path / "rf.db"
    _seed_db(db_path)
    preds = load_predictions(db_path)
    percentiles = latency_percentiles(preds, percentiles=(0.5,))
    assert percentiles.iloc[0] > 0
