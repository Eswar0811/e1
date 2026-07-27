from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from rf_pipeline.evaluation.db import init_db, insert_evaluation_run
from rf_pipeline.evaluation.exporters import export_metrics_csv, export_metrics_json, export_metrics_sqlite
from rf_pipeline.evaluation.metrics import compute_metrics
from rf_pipeline.inference.engine import PredictionResult


def _make_results() -> list[PredictionResult]:
    # 3 correct, 1 wrong, across two labels -- known accuracy = 0.75
    return [
        PredictionResult("a", 0.9, {"a": 0.9, "b": 0.1}, latency_ms=1.0, true_label="a"),
        PredictionResult("a", 0.8, {"a": 0.8, "b": 0.2}, latency_ms=1.0, true_label="a"),
        PredictionResult("b", 0.7, {"a": 0.3, "b": 0.7}, latency_ms=2.0, true_label="b"),
        PredictionResult("b", 0.6, {"a": 0.6, "b": 0.4}, latency_ms=2.0, true_label="a"),
    ]


def test_compute_metrics_accuracy_and_confusion_matrix():
    results = _make_results()
    metrics = compute_metrics(results, labels=["a", "b"])
    assert metrics.accuracy == pytest.approx(0.75)
    assert metrics.num_samples == 4
    assert metrics.confusion_matrix == [[2, 1], [0, 1]]
    assert metrics.per_label_accuracy["a"] == pytest.approx(2 / 3)
    assert metrics.per_label_accuracy["b"] == pytest.approx(1.0)
    assert metrics.mean_latency_ms == pytest.approx(1.5)


def test_compute_metrics_requires_true_labels():
    results = [PredictionResult("a", 0.5, {"a": 0.5}, latency_ms=0.0, true_label=None)]
    with pytest.raises(ValueError):
        compute_metrics(results, labels=["a"])


def test_compute_metrics_requires_nonempty_results():
    with pytest.raises(ValueError):
        compute_metrics([], labels=["a"])


def test_export_metrics_csv_and_json(tmp_path: Path):
    metrics = compute_metrics(_make_results(), labels=["a", "b"])
    csv_path, json_path = tmp_path / "m.csv", tmp_path / "m.json"
    export_metrics_csv(metrics, csv_path)
    export_metrics_json(metrics, json_path)
    assert csv_path.exists() and json_path.exists()
    assert "accuracy" in csv_path.read_text()


def test_sqlite_schema_and_insert(tmp_path: Path):
    db_path = tmp_path / "rf.db"
    init_db(db_path)
    with closing(sqlite3.connect(db_path)) as conn:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"evaluation_runs", "predictions"} <= tables

    metrics = compute_metrics(_make_results(), labels=["a", "b"])
    insert_evaluation_run(db_path, "run-1", "2026-01-01T00:00:00", "ds", "lightweight_cnn", metrics, _make_results())
    with closing(sqlite3.connect(db_path)) as conn:
        row = conn.execute("SELECT accuracy, num_samples FROM evaluation_runs WHERE run_id = ?", ("run-1",)).fetchone()
        pred_count = conn.execute("SELECT COUNT(*) FROM predictions WHERE run_id = ?", ("run-1",)).fetchone()[0]
    assert row == (0.75, 4)
    assert pred_count == 4


def test_export_metrics_sqlite_helper(tmp_path: Path):
    metrics = compute_metrics(_make_results(), labels=["a", "b"])
    db_path = tmp_path / "rf.db"
    export_metrics_sqlite(
        metrics, _make_results(), db_path, run_id="r2", dataset_name="ds", model_architecture="baseline_cnn"
    )
    with closing(sqlite3.connect(db_path)) as conn:
        assert conn.execute("SELECT COUNT(*) FROM evaluation_runs").fetchone()[0] == 1
